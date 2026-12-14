#pragma once

#include <filesystem>
#include <vector>
#include <QJsonObject>
#include <enums_objects.h>
#include <kernels.h>

class PlaneXfl;

namespace flow5_research {

struct AnalysisOptions {
    xfl::enumAnalysisMethod method;
    double speed;
    std::vector<double> alphas;
    int quadrature_order = 5;
    bool nintcheu_fata = true;
    bool double_precision = true;
    double far_field = 10.0;
    double wake_length = 30.0;
    double wake_growth = 1.1;
    flow5::kernels::Selection kernels;
    int wake_streamwise_panels = 0;
};

struct ExecutionOptions {
    int threads = 1;
    int blas_threads = 0;
    bool quiet = false;
};

// The caller owns the flow5 session and provides a plane registered in Objects3d.
QJsonObject run_simulation(PlaneXfl &plane, bool thin_surfaces,
                           const AnalysisOptions &analysis_options,
                           const ExecutionOptions &execution,
                           const std::filesystem::path &output);

} // namespace flow5_research
