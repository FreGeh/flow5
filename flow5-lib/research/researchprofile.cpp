#include "researchprofile.h"

#ifdef FLOW5_RESEARCH_PROFILE
#include <atomic>
#include <cmath>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <locale>
#include <mutex>
#include <string>

namespace researchprofile {
namespace {
using Clock = std::chrono::steady_clock;
const auto epoch = Clock::now();
const char *output = std::getenv("FLOW5_PROFILE");
const char *requested = std::getenv("FLOW5_PROFILE_MODE");
const std::string mode = requested ? requested : "off";
const char *capture = std::getenv("FLOW5_CAPTURE");
std::mutex outputMutex;
std::atomic<Id> serial{1};
thread_local Scope *scope = nullptr;
thread_local Id scopeId = 0, lane = 0;
thread_local KernelCounts *kernelCounts = nullptr;

std::ofstream &stream()
{
    static std::ofstream file = [] {
        std::ofstream result(output, std::ios::trunc);
        if (!result) std::cerr << "Cannot open flow5 research profile\n";
        result.imbue(std::locale::classic());
        result << std::setprecision(17);
        result << "{\"schema_version\":1,\"mode\":\"" << mode << "\"}\n";
        return result;
    }();
    return file;
}

template<class T>
void observe(const char *name, const T *data, std::size_t rows, std::size_t cols)
{
    if (!statistics()) return;
    const auto size = rows * cols;
    std::size_t count = 0;
    double mean = 0, m2 = 0;
    double lo = std::numeric_limits<double>::infinity(), hi = -lo;
    for (std::size_t i = 0; i < size; ++i) {
        const double value = data[i];
        if (!std::isfinite(value)) continue;
        lo = std::min(lo, value);
        hi = std::max(hi, value);
        const double delta = value - mean;
        mean += delta / double(++count);
        m2 += delta * (value - mean);
    }
    const bool selected = mode == "trace" && capture && std::string(capture) == name;
    const bool small = size > 0 && size <= 100000;
    const std::string filename = std::string(name) + "-" + std::to_string(current()) + ".csv";
    bool exported = false;
    if (selected && small) {
        std::ofstream csv(std::filesystem::path(output).parent_path() / filename);
        csv.imbue(std::locale::classic());
        csv << std::setprecision(17);
        for (std::size_t row = 0; row < rows; ++row) {
            for (std::size_t col = 0; col < cols; ++col) {
                if (col) csv << ',';
                csv << data[row * cols + col];
            }
            csv << '\n';
        }
        csv.close();
        exported = bool(csv);
    }
    std::lock_guard lock(outputMutex);
    auto &out = stream();
    out << "{\"kind\":\"array\",\"parent\":" << current()
        << ",\"name\":\"" << name << "\",\"shape\":[" << rows << ',' << cols
        << "],\"dtype\":\"" << (sizeof(T) == 8 ? "float64" : "float32")
        << "\",\"nonfinite\":" << size - count;
    if (count) out << ",\"min\":" << lo << ",\"max\":" << hi << ",\"mean\":" << mean
                   << ",\"std\":" << std::sqrt(std::max(0.0, m2 / double(count)));
    else out << ",\"min\":null,\"max\":null,\"mean\":null,\"std\":null";
    if (exported) out << ",\"file\":\"" << filename << '"';
    else if (selected) out << ",\"capture_failure\":\"" << (small ? "write_failed" : "size_limit") << '"';
    out << "}\n";
}
} // namespace

bool enabled() { return output && (mode == "timing" || mode == "statistics" || mode == "trace"); }
bool statistics() { return enabled() && mode != "timing"; }
Id current() { return scopeId; }
Id allocateId() { return serial.fetch_add(1, std::memory_order_relaxed); }
KernelCounts *& activeKernelCounts() { return kernelCounts; }

Scope::Scope(const char *name, Id parent) : name_(name)
{
    if (!enabled()) return;
    if (!lane) lane = allocateId();
    id_ = allocateId();
    parent_ = parent ? parent : scopeId;
    previous_ = scope;
    scope = this;
    scopeId = id_;
    start_ = Clock::now();
}

Scope::~Scope()
{
    if (!id_) return;
    const auto end = Clock::now();
    const auto elapsed = std::chrono::duration_cast<std::chrono::nanoseconds>(end - start_);
    scope = previous_;
    scopeId = previous_ ? previous_->id_ : 0;
    if (previous_) previous_->nested_ += elapsed;
    std::lock_guard lock(outputMutex);
    stream() << "{\"kind\":\"scope\",\"id\":" << id_ << ",\"parent\":" << parent_
             << ",\"lane\":" << lane << ",\"name\":\"" << name_
             << "\",\"start_ns\":" << std::chrono::duration_cast<std::chrono::nanoseconds>(start_ - epoch).count()
             << ",\"elapsed_ns\":" << elapsed.count()
             << ",\"self_lane_ns\":" << (elapsed - nested_).count() << "}\n";
}

MatrixBlockCounts::MatrixBlockCounts()
{
    if (!statistics()) return;
    previous_ = kernelCounts;
    kernelCounts = values = &data_;
}

MatrixBlockCounts::~MatrixBlockCounts()
{
    if (!values) return;
    kernelCounts = previous_;
    counts(data_);
}

void counts(const KernelCounts &c)
{
    std::lock_guard lock(outputMutex);
    stream() << "{\"kind\":\"counts\",\"parent\":" << current()
             << ",\"potential_pairs\":" << c.potentialPairs << ",\"velocity_pairs\":" << c.velocityPairs
             << ",\"reflected_pairs\":" << c.reflectedPairs << ",\"self_basis\":" << c.self
             << ",\"coplanar_basis\":" << c.coplanar << ",\"far_basis\":" << c.far
             << ",\"nf_basis\":" << c.nf << ",\"mc_basis\":" << c.mc << "}\n";
}

void routine(const char *name, int order, int calls)
{
    if (!enabled()) return;
    std::lock_guard lock(outputMutex);
    stream() << "{\"kind\":\"routine\",\"parent\":" << current() << ",\"name\":\""
             << name << "\",\"order\":" << order << ",\"calls\":" << calls << "}\n";
}

void array(const char *name, const double *data, std::size_t rows, std::size_t cols)
{ observe(name, data, rows, cols); }
void array(const char *name, const float *data, std::size_t rows, std::size_t cols)
{ observe(name, data, rows, cols); }

} // namespace researchprofile
#endif
