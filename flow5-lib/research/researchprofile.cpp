#include "researchprofile.h"

#ifdef FLOW5_RESEARCH_PROFILE
#include <algorithm>
#include <atomic>
#include <charconv>
#include <string_view>
#include <panel3.h>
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
const char *liveOutput = std::getenv("FLOW5_PROFILE_LIVE");
const char *output = std::getenv("FLOW5_PROFILE");
const char *requested = std::getenv("FLOW5_PROFILE_MODE");
const std::string mode = requested ? requested : "off";
const char *capture = std::getenv("FLOW5_CAPTURE");
const char *requestedCounters = std::getenv("FLOW5_PROFILE_COUNTERS");
const char *requestedArrayStats = std::getenv("FLOW5_PROFILE_ARRAY_STATS");
bool flag(const char *value) { return value ? std::string_view(value) == "1" : mode != "timing"; }
const bool countersEnabled = flag(requestedCounters);
const bool arrayStatsEnabled = flag(requestedArrayStats);
const unsigned maxDepth = [] {
    unsigned depth = std::numeric_limits<unsigned>::max();
    if (const char *value = std::getenv("FLOW5_PROFILE_DEPTH")) {
        std::string_view text(value);
        unsigned parsed = 0;
        auto [end, error] = std::from_chars(text.data(), text.data() + text.size(), parsed);
        if (error == std::errc{} && end == text.data() + text.size()) depth = parsed;
    }
    return depth;
}();
const std::vector<std::string_view> requestedStages = [] {
    std::vector<std::string_view> stages;
    if (const char *value = std::getenv("FLOW5_PROFILE_STAGES")) {
        std::string_view rest(value);
        while (!rest.empty()) {
            const auto comma = rest.find(',');
            stages.push_back(rest.substr(0, comma));
            if (comma == std::string_view::npos) break;
            rest.remove_prefix(comma + 1);
        }
    }
    return stages;
}();
const bool referenceRequested = capture && std::string_view(capture) == "kernel_reference";
const bool pairsRequested = capture && std::string_view(capture) == "kernel_pairs";
std::mutex outputMutex;
std::atomic<Id> serial{1};
thread_local Scope *scope = nullptr;
thread_local Id scopeId = 0, lane = 0;
thread_local unsigned scopeDepth = 0;
thread_local KernelCounts *kernelCounts = nullptr;

struct TraceFile {
    std::ofstream file{output, std::ios::trunc};
    TraceFile()
    {
        file.imbue(std::locale::classic());
        file << std::setprecision(17);
        file << "{\"schema_version\":2,\"mode\":\"" << mode
             << "\",\"counters\":" << (countersEnabled ? "true" : "false")
             << ",\"array_statistics\":" << (arrayStatsEnabled ? "true" : "false") << "}\n";
    }
    ~TraceFile()
    {
        file << "{\"kind\":\"complete\"}\n";
        file.close();
        if (!file) std::cerr << "Could not write complete flow5 research profile\n";
    }
};

std::ofstream &stream()
{
    static TraceFile trace;
    return trace.file;
}

void jsonString(std::ostream &out, std::string_view value)
{
    static constexpr char hex[] = "0123456789abcdef";
    out << '"';
    for (unsigned char c : value) {
        if (c == '"' || c == '\\') out << '\\' << static_cast<char>(c);
        else if (c < 32) out << "\\u00" << hex[c >> 4] << hex[c & 15];
        else out << static_cast<char>(c);
    }
    out << '"';
}

// The interactive sidecar is independent of the canonical profile schema.
void liveStage(Id id, const char *name, long long elapsed)
{
    static std::mutex mutex;
    std::lock_guard lock(mutex);
    static std::ofstream out(liveOutput, std::ios::trunc);
    out << id << ' ' << elapsed << ' ' << name << '\n' << std::flush;
}

std::string_view sourcePath(std::string_view path)
{
    for (auto prefix : {std::string_view("flow5-lib/"), std::string_view("research/native/")})
        if (const auto offset = path.find(prefix); offset != std::string_view::npos)
            return path.substr(offset);
    return path;
}

template<class T>
void observe(const char *name, const T *data, std::size_t rows, std::size_t cols)
{
    if (!observeArrays() || pairsRequested) return;
    const auto size = rows * cols;
    const std::string_view field(name);
    const bool selected = mode == "trace" && capture &&
        (field == capture || (referenceRequested &&
            (field == "matrix_before_lu" || field == "unit_rhs_x" ||
             field == "unit_solution_x" || field == "surface_velocity" ||
             field == "pressure_coefficients")));
    if (!arrayStatsEnabled && !selected) return;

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
        << "\",\"layout\":\"row-major\",\"nonfinite\":" << size - count;
    if (arrayStatsEnabled && count) out << ",\"min\":" << lo << ",\"max\":" << hi << ",\"mean\":" << mean
                   << ",\"std\":" << std::sqrt(std::max(0.0, m2 / double(count)));
    else out << ",\"min\":null,\"max\":null,\"mean\":null,\"std\":null";
    if (exported) out << ",\"file\":\"" << filename << '"';
    else if (selected) out << ",\"capture_failure\":\"" << (small ? "write_failed" : "size_limit") << '"';
    out << "}\n";
}
} // namespace

bool enabled() { return output && (mode == "timing" || mode == "statistics" || mode == "trace"); }
bool observeArrays() { return enabled() && !pairsRequested && (arrayStatsEnabled || mode == "trace"); }
bool kernelReference() { return enabled() && mode == "trace" && referenceRequested; }
bool kernelPairs() { return enabled() && mode == "trace" && (referenceRequested || pairsRequested); }
thread_local std::vector<QuadratureBranch> *sampledBranches = nullptr;

void referenceVelocity(const std::vector<Vector3d> &velocity)
{
    if (!kernelReference()) return;
    std::vector<double> xyz;
    xyz.reserve(velocity.size() * 3);
    for (const auto &v : velocity) xyz.insert(xyz.end(), {v.x, v.y, v.z});
    array("surface_velocity", xyz.data(), velocity.size(), 3);
}

void PairSample::write(const char *name, int row, int column,
                       const Panel3 &receiver, const Panel3 &emitter,
                       const double *values, std::size_t count) const
{
    std::lock_guard lock(outputMutex);
    auto &out = stream();
    auto vertices = [&](const Panel3 &panel) {
        out << '[';
        for (int i = 0; i < 3; ++i) {
            if (i) out << ',';
            const auto &v = panel.vertexAt(i);
            out << '[' << v.x << ',' << v.y << ',' << v.z << ']';
        }
        out << ']';
    };

    out << "{\"kind\":\"kernel_pair\",\"schema_version\":1,\"parent\":" << current()
        << ",\"name\":\"" << name << "\",\"row\":" << row
        << ",\"column\":" << column << ",\"self\":" << (row == column ? "true" : "false")
        << ",\"receiver\":";
    vertices(receiver);
    out << ",\"emitter\":";
    vertices(emitter);
    out << ",\"branches\":[";
    bool first = true;
    for (const auto &entry : branches_) {
        if (!first) out << ',';
        first = false;
        const auto &[x, y, z] = entry.point;
        out << "{\"name\":\"" << entry.name << "\",\"point\":[" << x << ',' << y << ',' << z << "]}";
    }
    out << "],\"values\":[";
    for (std::size_t i = 0; i < count; ++i) {
        if (i) out << ',';
        if (std::isfinite(values[i])) out << values[i];
        else out << "null";
    }
    out << "]}\n";
}
Id current() { return scopeId; }
unsigned currentDepth() { return scopeDepth; }
Id allocateId() { return serial.fetch_add(1, std::memory_order_relaxed); }
KernelCounts *& activeKernelCounts() { return kernelCounts; }

Scope::Scope(const char *name, Id parent, unsigned workerDepth, std::source_location source)
    : name_(name), source_(source)
{
    if (!enabled()) return;
    active_ = true;
    previous_ = scope;
    previousId_ = scopeId;
    previousDepth_ = scopeDepth;
    scopeDepth = previous_ ? scopeDepth + 1 : workerDepth;
    parent_ = parent ? parent : scopeId;
    scope = this;
    if (!previous_ && parent) scopeId = parent;
    if (scopeDepth <= maxDepth &&
        (scopeDepth == 0 || requestedStages.empty() ||
         std::find(requestedStages.begin(), requestedStages.end(), name) != requestedStages.end()))
    {
        if (!lane) lane = allocateId();
        id_ = allocateId();
        scopeId = id_;
    }
    if (liveOutput && id_ && !parent)
        liveStage(id_, name_, -1);
    start_ = Clock::now();
}

Scope::~Scope()
{
    if (!active_) return;
    const auto end = Clock::now();
    const auto elapsed = std::chrono::duration_cast<std::chrono::nanoseconds>(end - start_);
    scope = previous_;
    scopeId = previousId_;
    scopeDepth = previousDepth_;
    if (previous_) previous_->nested_ += elapsed;
    if (!id_) return;
    if (liveOutput && parent_ == previousId_ && (previous_ || !parent_))
        liveStage(id_, name_, elapsed.count());
    std::lock_guard lock(outputMutex);
    auto &out = stream();
    out << "{\"kind\":\"scope\",\"id\":" << id_ << ",\"parent\":" << parent_
        << ",\"lane\":" << lane << ",\"name\":";
    jsonString(out, name_);
    out << ",\"stage_id\":";
    jsonString(out, name_);
    out << ",\"file\":";
    jsonString(out, sourcePath(source_.file_name()));
    out << ",\"line\":" << source_.line() << ",\"start_ns\":" << std::chrono::duration_cast<std::chrono::nanoseconds>(start_ - epoch).count()
             << ",\"elapsed_ns\":" << elapsed.count()
             << ",\"self_lane_ns\":" << (elapsed - nested_).count() << "}\n";
}

MatrixBlockCounts::MatrixBlockCounts()
{
    if (!enabled() || !countersEnabled) return;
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
