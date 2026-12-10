#ifndef FLOW5_RESEARCH_PROFILE_H
#define FLOW5_RESEARCH_PROFILE_H

#include <chrono>
#include <cstddef>
#include <cstdint>

namespace researchprofile {

using Id = std::uint64_t;
struct KernelCounts {
    std::uint64_t self = 0, coplanar = 0, far = 0, nf = 0, mc = 0;
    std::uint64_t potentialPairs = 0, velocityPairs = 0, reflectedPairs = 0;
};

#ifdef FLOW5_RESEARCH_PROFILE
bool enabled();
bool statistics();
Id current();
std::uint64_t allocateId();
KernelCounts *& activeKernelCounts();
void counts(const KernelCounts &counts);
void routine(const char *name, int order, int calls);
void array(const char *name, const double *data, std::size_t rows, std::size_t cols);
void array(const char *name, const float *data, std::size_t rows, std::size_t cols);
#endif

class Scope {
public:
#ifdef FLOW5_RESEARCH_PROFILE
    explicit Scope(const char *name, Id parent = 0);
    ~Scope();
    Scope(const Scope &) = delete;
    Scope &operator=(const Scope &) = delete;
private:
    const char *name_;
    Id id_ = 0, parent_ = 0;
    Scope *previous_ = nullptr;
    std::chrono::steady_clock::time_point start_;
    std::chrono::nanoseconds nested_{0};
#else
    explicit Scope(const char *, Id = 0) {}
#endif
};

#ifdef FLOW5_RESEARCH_PROFILE
class MatrixBlockCounts {
public:
    MatrixBlockCounts();
    ~MatrixBlockCounts();
    KernelCounts *values = nullptr;
private:
    KernelCounts data_;
    KernelCounts *previous_ = nullptr;
};
#endif

} // namespace researchprofile

#ifdef FLOW5_RESEARCH_PROFILE
#define FL5_SCOPE(name) researchprofile::Scope researchScope{name}
#define FL5_TIMED(name, ...) do { researchprofile::Scope stage{name}; __VA_ARGS__; } while (false)
#define FL5_OBSERVE(...) __VA_ARGS__
#else
#define FL5_SCOPE(name) ((void)0)
#define FL5_TIMED(name, ...) __VA_ARGS__
#define FL5_OBSERVE(...)
#endif
#endif
