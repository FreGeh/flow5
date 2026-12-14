#include "kernels.h"

#include <bit>
#include <cstdint>
#include <stdexcept>

#ifdef FLOW5_QANT_SDK
#include <qant_native_computing_toolkit.h>
#include <researchprofile.h>

#include <algorithm>
#include <charconv>
#include <cmath>
#include <cstdlib>
#include <memory>
#include <new>
#endif

namespace flow5::kernels {
namespace {

// Match the zero-noise GEMM in Q.ANT's Photonic Primer: BF16 inputs and output,
// with accumulation delegated to the shared contraction on the host.
double roundBfloat16(double value)
{
    auto bits = std::bit_cast<std::uint32_t>(static_cast<float>(value));
    if ((bits & 0x7f800000u) == 0x7f800000u)
        return std::bit_cast<float>(bits); // Preserve infinities and NaNs.
    bits += 0x7fffu + ((bits >> 16) & 1u); // Round to nearest, ties to even.
    return std::bit_cast<float>(bits & 0xffff0000u);
}

void primerContraction(const QuadratureBatch &batch)
{
    thread_local std::vector<SourceBlock> weights;
    thread_local std::vector<double> potentials;
    weights.assign(batch.weights.begin(), batch.weights.end());
    potentials.assign(batch.potentials.begin(), batch.potentials.end());
    for (auto &point : weights)
        for (auto &value : point)
            value = roundBfloat16(value);
    for (auto &value : potentials)
        value = roundBfloat16(value);

    contractCpu({weights, potentials, batch.output, batch.columns});
    for (auto &value : batch.output)
        value = roundBfloat16(value);
}

#ifdef FLOW5_QANT_SDK
namespace sdk = qant_native_computing_toolkit;
static_assert(QANT_NATIVE_COMPUTING_TOOLKIT_MAJOR_VERSION == 2 &&
              QANT_NATIVE_COMPUTING_TOOLKIT_MINOR_VERSION == 5,
              "flow5 requires the Q.ANT SDK 2.5 C API");

int deviceId()
{
    const char *env = std::getenv("FLOW5_QANT_DEVICE");
    if (!env)
        return 0;
    const std::string_view value(env);
    int id = 0;
    const auto end = value.data() + value.size();
    const auto result = std::from_chars(value.data(), end, id);
    if (result.ec != std::errc{} || result.ptr != end || id < 0)
        throw std::invalid_argument("FLOW5_QANT_DEVICE must be a nonnegative device ID");
    return id;
}

struct Device
{
    const int id = deviceId();
    QantSdkInfo info;

    Device()
    {
        constexpr auto stringSize = QANT_NATIVE_COMPUTING_TOOLKIT_DEFAULT_CHAR_ARR_LENGTH;
        constexpr sdk::generic::QantDeviceCapability capability = sdk::generic::Mul;
        constexpr std::size_t initialCapacity = 8;
        auto capacity = initialCapacity;
        for (;;)
        {
            auto ids = std::make_unique<std::uint32_t[]>(capacity);
            auto serials = std::make_unique<char[][stringSize]>(capacity);
            std::size_t count = 0;
            const int status = sdk::generic::get_available_npus(
                &capability, 1, ids.get(), serials.get(), capacity, &count);
            if (count > capacity)
            {
                capacity = count;
                continue;
            }
            if (status != 0)
                throw std::runtime_error("qant-sdk device enumeration failed");
            const auto match = std::find(ids.get(), ids.get() + count, static_cast<std::uint32_t>(id));
            if (match != ids.get() + count)
                info.deviceSerial = serials[match - ids.get()];
            break;
        }
        if (info.deviceSerial.empty())
            throw std::runtime_error("qant-sdk device " + std::to_string(id) + " is unavailable or lacks matrix multiplication");

        char driver[stringSize]{};
        if (sdk::info::get_driver_info(id, driver, sizeof driver) != 0)
            throw std::runtime_error("qant-sdk could not identify the selected device driver");
        info.driver = std::string(driver, std::find(driver, driver + sizeof driver, '\0'));
        info.backend = info.driver.starts_with("cpu-backend") ? "cpu-backend" : "photonic";
        if (info.backend != FLOW5_QANT_BACKEND)
            throw std::runtime_error("qant-sdk expected " FLOW5_QANT_BACKEND ", found " + info.backend);
        info.version = FLOW5_QANT_VERSION;
        info.deviceId = id;
        if (sdk::generic::init_npu(id) != 0)
            throw std::runtime_error("qant-sdk could not initialize device " + std::to_string(id));
    }

    ~Device() { sdk::generic::release_npu(id); }
    Device(const Device &) = delete;
    Device &operator=(const Device &) = delete;
};

const Device &device()
{
    static const Device context;
    return context;
}

using Bfloat16 = std::uint16_t;
constexpr DLDataType bfloat16Type{kDLBfloat, 16, 1};
constexpr std::align_val_t pageAlignment{4096};

struct AlignedBuffer
{
    struct Free
    {
        void operator()(Bfloat16 *data) const { ::operator delete(data, pageAlignment); }
    };
    std::unique_ptr<Bfloat16, Free> data;
    std::size_t capacity = 0;

    Bfloat16 *reserve(std::size_t size)
    {
        if (size > capacity)
        {
            data.reset(static_cast<Bfloat16 *>(::operator new(size * sizeof(Bfloat16), pageAlignment)));
            capacity = size;
        }
        return data.get();
    }
};

Bfloat16 packBfloat16(double value)
{
    auto bits = std::bit_cast<std::uint32_t>(static_cast<float>(value));
    if (std::isnan(value))
        return 0x7fc0u;
    if ((bits & 0x7f800000u) != 0x7f800000u)
        bits += 0x7fffu + ((bits >> 16) & 1u);
    return static_cast<Bfloat16>(bits >> 16);
}

struct TensorView
{
    std::int64_t shape[2];
    std::int64_t strides[2];
    DLManagedTensorVersioned tensor;

    TensorView(Bfloat16 *data, std::size_t rows, std::size_t columns)
        : shape{static_cast<std::int64_t>(rows), static_cast<std::int64_t>(columns)},
          strides{shape[1], 1},
          tensor{.version = {DLPACK_MAJOR_VERSION, DLPACK_MINOR_VERSION},
                 .manager_ctx = nullptr, .deleter = nullptr, .flags = DLPACK_FLAG_BITMASK_READ_ONLY,
                 .dl_tensor = {data, {kDLCPU, 0}, 2, bfloat16Type, shape, strides, 0}}
    {}
};

struct ReleaseTensor
{
    void operator()(DLManagedTensorVersioned *tensor) const
    {
        if (tensor->deleter)
            tensor->deleter(tensor);
    }
};

void sdkContraction(const QuadratureBatch &batch)
{
    const auto columns = batch.columns;
    if (columns != 1 && columns != 3)
        throw std::invalid_argument("Quadrature requires one or three emitter basis functions");
    const auto rows = batch.output.size() / 3;
    const auto points = batch.weights.size();
    if (batch.output.size() % (3 * columns) ||
        (rows == 0 ? !batch.potentials.empty() :
         batch.potentials.size() % rows || batch.potentials.size() / rows != points))
        throw std::invalid_argument("Quadrature batch dimensions do not match");
    if (rows == 0)
        return;
    if (points == 0)
    {
        std::ranges::fill(batch.output, 0.0);
        return;
    }

    const int id = device().id;
    thread_local AlignedBuffer featureBuffer, filterBuffer;
    Bfloat16 *features;
    Bfloat16 *filters;
    {
        FL5_SCOPE("qant_input_preparation");
        features = featureBuffer.reserve(batch.potentials.size());
        filters = filterBuffer.reserve(3 * points);
        for (std::size_t q = 0; q < points; ++q)
            for (std::size_t k = 0; k < 3; ++k)
                filters[k * points + q] = packBfloat16(batch.weights[q][k]);

        for (std::size_t row = 0; row < rows; ++row)
            for (std::size_t q = 0; q < points; ++q)
                features[row * points + q] =
                    packBfloat16(batch.potentials[(row / columns * points + q) * columns + row % columns]);
    }

    // Borrow inputs for the synchronous call. The SDK owns the returned tensor.
    TensorView featureView(features, rows, points);
    TensorView filterView(filters, 3, points);
    std::unique_ptr<DLManagedTensorVersioned, ReleaseTensor> result;
    {
        FL5_SCOPE("qant_sdk_execution");
        result.reset(sdk::native::linear_fprop(id, &featureView.tensor, &filterView.tensor));
    }
    if (!result)
        throw std::runtime_error("qant-sdk linear_fprop failed on device " + std::to_string(id));

    FL5_SCOPE("qant_output_conversion");
    const auto &out = result->dl_tensor;
    if (result->version.major != DLPACK_MAJOR_VERSION || !result->deleter ||
        !out.data || out.device.device_type != kDLCPU || out.device.device_id != 0 ||
        out.dtype.code != kDLBfloat || out.dtype.bits != 16 || out.dtype.lanes != 1 ||
        out.ndim != 2 || !out.shape || out.shape[0] != featureView.shape[0] || out.shape[1] != 3 ||
        (out.strides && (out.strides[0] != 3 || out.strides[1] != 1)) || out.byte_offset != 0)
        throw std::runtime_error("qant-sdk returned an unexpected DLPack tensor layout");

    const auto *values = static_cast<const Bfloat16 *>(out.data);
    for (std::size_t row = 0; row < rows; ++row)
        for (std::size_t k = 0; k < 3; ++k)
            batch.output[(row / columns * 3 + k) * columns + row % columns] =
                std::bit_cast<float>(std::uint32_t(values[row * 3 + k]) << 16);
}
#endif

} // namespace

Doublet qantDoublet(std::string_view) { return {}; }
Source qantSource(std::string_view) { return {}; }

Contraction qantContraction(std::string_view name)
{
    if (name == "qant-model")
        return primerContraction;
    if (name == "qant-sdk")
    {
        qantSdkInfo(); // Validate the device before assembly workers start.
#ifdef FLOW5_QANT_SDK
        return sdkContraction;
#endif
    }
    return {};
}

const QantSdkInfo &qantSdkInfo()
{
#ifdef FLOW5_QANT_SDK
    return device().info;
#else
    throw std::runtime_error("qant-sdk requires a flow5 build with the native Q.ANT SDK");
#endif
}

} // namespace flow5::kernels
