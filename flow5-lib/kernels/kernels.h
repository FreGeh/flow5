#pragma once

#include <array>
#include <functional>
#include <span>
#include <string>
#include <string_view>
#include <vector>

#include <panel3.h>

namespace flow5::kernels {

using SourceBlock = std::array<double, 3>;
using DoubletBlock = Panel3::DoubletBlock;

struct Selection
{
    std::string doublet = "cpu";
    std::string source = "cpu";
    std::string quadrature = "cpu";
};

/**
 * Contract point samples for one receiver and a batch of emitters.
 * The interface stores FP64 values. The default CPU kernel computes in FP64.
 * Explicit experimental models may quantize the inputs and outputs.
 * \f[ C_{jkl}=\sum_{q=0}^{Q-1} W_{qk}\Phi_{jql} \f]
 *
 * Weights are [point][receiver basis], with three receiver basis functions.
 * Potentials are contiguous [emitter][point][emitter basis]; columns is 1
 * for uniform sources or 3 for linear doublets. Output is contiguous
 * [emitter][receiver basis][emitter basis]. Inputs and output do not alias.
 * The caller may include area in the weights or scale the output afterward.
 */
struct QuadratureBatch
{
    std::span<const SourceBlock> weights;
    std::span<const double> potentials;
    std::span<double> output;
    unsigned columns;
};
using Contraction = std::function<void(const QuadratureBatch &)>;

/**
 * Evaluate one receiver triangle against ordered, initialized emitters in FP64.
 * Self is the emitter index for the same panel, or -1. samplePairs enables
 * the research profiler's sparse pair capture for the full receiver row.
 */
struct ReceiverRow
{
    const Panel3 &receiver;
    std::span<const Panel3> emitters;
    int self;
    bool samplePairs = false;
};

/** Scratch is owned by an assembly worker and reused across receiver rows. */
struct Workspace
{
    std::vector<Vector3d> points;
    std::vector<SourceBlock> weights;
    std::vector<double> potentials;
    std::vector<double> contracted;
};

/**
 * \f[ A_{jkl}=|T_i|\sum_q w_q B_{ik}(x_q)\phi_{jl}(x_q) \f]
 * Output has one row-major 3-by-3 block per emitter. The self term uses the
 * interior jump. Off-panel evaluation retains the panel's far-field and
 * coplanar rules. The output and inputs do not alias.
 */
using Doublet = std::function<void(const ReceiverRow &, std::span<DoubletBlock>,
                                   const Contraction &, Workspace &)>;

/**
 * \f[ S_{jk}=|T_i|\sum_q w_q B_{ik}(x_q)\phi^{source}_j(x_q) \f]
 * Output has three coefficients per emitter, in receiver basis order.
 * Mid-surface emitters have no source singularity and produce zero blocks.
 */
using Source = std::function<void(const ReceiverRow &, std::span<SourceBlock>,
                                  const Contraction &, Workspace &)>;

struct Set
{
    Doublet doublet;
    Source source;
    // Empty selects the fused CPU contraction. Alternate contractions receive
    // a complete receiver row of sampled values with reusable worker storage.
    Contraction quadrature;
};

/** Resolve implementations once, before assembly. Unknown names throw. */
FL5LIB_EXPORT Set resolve(const Selection &selection);
FL5LIB_EXPORT const Set &cpu();
FL5LIB_EXPORT const Doublet &cpuBatchedDoublet();
FL5LIB_EXPORT void contractCpu(const QuadratureBatch &batch);

struct QantSdkInfo
{
    std::string version;
    std::string backend;
    std::string driver;
    std::string deviceSerial;
    int deviceId;
};
FL5LIB_EXPORT const QantSdkInfo &qantSdkInfo();

// Q.ANT-specific factories live in qant.cpp. A callable may capture a persistent
// RAII context. It must support simultaneous calls from assembly workers.
Doublet qantDoublet(std::string_view name);
Source qantSource(std::string_view name);
Contraction qantContraction(std::string_view name);

} // namespace flow5::kernels
