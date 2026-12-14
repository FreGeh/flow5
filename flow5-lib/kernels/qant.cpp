#include "kernels.h"

#include <bit>
#include <cstdint>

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

} // namespace

Doublet qantDoublet(std::string_view) { return {}; }
Source qantSource(std::string_view) { return {}; }

Contraction qantContraction(std::string_view name)
{
    if (name == "qant-model")
        return primerContraction;
    return {};
}

} // namespace flow5::kernels
