#pragma once

#include <filesystem>
#include <QJsonObject>
#include <enums_objects.h>

class PlaneXfl;

namespace flow5_research {

struct AnalysisOptions {
    xfl::enumAnalysisMethod method;
    double speed;
    double alpha;
    bool batched_doublet = false;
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
