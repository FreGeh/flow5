#include <algorithm>
#include "simulation.h"
#include "researchprofile.h"
#include "mesh_identity.h"

#include <chrono>
#include <fstream>
#include <stdexcept>

#include <flow5-io.h>
#include <objects3d.h>
#include <panelanalysis.h>
#include <planeopp.h>
#include <planepolar.h>
#include <planetask.h>
#include <planexfl.h>

namespace flow5_research {
namespace {

QJsonObject simulation_summary(
    double solver_seconds,
    int actual_triangles,
    int pressure_panels,
    int matrix_size,
    double matrix_memory_mib,
    const std::string &mesh_hash,
    bool quiet_solver,
    bool batched_doublet,
    const PlaneOpp &opp,
    double pressure_export_seconds,
    double mesh_export_seconds,
    const PanelAnalysis &analysis,
    const PlanePolar &polar)
{
    const int lu_limit = analysis.effectiveLUThreadLimit();
    const QJsonObject numerical{
        {"precision", PanelAnalysis::bDoublePrecision() ? "double" : "single"},
        {"quadrature_order", Panel3::quadratureOrder()},
        {"integral_method", Panel3::usingNintcheuFataMethod() ? "nintcheu-fata" : "alternate"},
        {"far_field_panel_lengths", Panel3::RFF()},
        {"boundary_condition", polar.bDirichlet() ? "dirichlet" : "neumann"},
        {"thin_surfaces", polar.bThinSurfaces()},
        {"viscous", polar.isViscous()},
        {"vorton_wake", polar.bVortonWake()},
        {"wake_streamwise_panels", polar.NXWakePanel4()},
        {"wake_length_factor", polar.totalWakeLengthFactor()},
        {"wake_panel_growth", polar.wakePanelFactor()},
        {"assembly_threads", analysis.assemblyThreadCount()},
        {"lu_thread_limit", lu_limit > 0 ? QJsonValue(lu_limit) : QJsonValue(QJsonValue::Null)},
    };
    return {
        {"schema_version", 1},
        {"potential_backend", batched_doublet ? "cpu-batched" : "reference"},
        {"aerodynamics", QJsonObject{{"cl", opp.aeroForces().CL()}, {"cdi", opp.aeroForces().CDi()}}},
        {"solver_seconds", solver_seconds},
        {"pressure_export_seconds", pressure_export_seconds},
        {"mesh_export_seconds", mesh_export_seconds},
        {"actual_triangles", actual_triangles},
        {"pressure_panels", pressure_panels},
        {"matrix_size", matrix_size},
        {"influence_matrix_memory_mib", matrix_memory_mib},
        {"mesh_hash", QString::fromStdString(mesh_hash)},
        {"quiet_solver", quiet_solver},
        {"numerical_settings", numerical},
    };
}

} // namespace

/**
 * @stage{sphere_driver}
 * Build the solver mesh, configure the operating point, run the solver and export pressure and geometry.
 * @stage{wing_driver}
 * The same simulation path handles the rectangular wing and the sphere.
 */
QJsonObject run_simulation(PlaneXfl &plane, bool thin_surfaces,
                           const AnalysisOptions &analysis_options,
                           const ExecutionOptions &execution,
                           const std::filesystem::path &output)
{
    if (analysis_options.batched_doublet &&
        (thin_surfaces || analysis_options.method != xfl::TRILINEAR))
        throw std::runtime_error("cpu-batched requires thick TriLinear panels");
    FL5_TIMED("prepare_plane", plane.makePlane(!thin_surfaces, false, true));
    const std::string mesh_hash = flow5_research::compute_trimesh_hash(plane.triMesh());
    const int actual_triangles = plane.triMesh().nPanels();
    // The upstream pressure export traverses wing strips and omits tip caps.
    const auto &panels = plane.triMesh().panels();
    const int pressure_panels = actual_triangles - static_cast<int>(
        std::count_if(panels.begin(), panels.end(), [](const Panel3 &panel) {
            return panel.isSidePanel();
        }));
    FL5_OBSERVE(
        if (researchprofile::kernelPairs()) {
            const int limit = researchprofile::kernelReference() ? 80 : 5120;
            if (thin_surfaces || analysis_options.method != xfl::TRILINEAR ||
                actual_triangles < 1 || actual_triangles > limit)
                throw std::runtime_error("Capture requires a thick TriLinear case within the panel limit");
        }
    )

    PlanePolar *polar = nullptr;
    {
        FL5_SCOPE("configure_analysis");
        polar = new PlanePolar;
        polar->setName("benchmark");
        polar->setPlaneName(plane.name());
        polar->setType(xfl::T1POLAR);
        polar->setAnalysisMethod(analysis_options.method);
        polar->setThinSurfaces(thin_surfaces);
        polar->setBoundaryCondition(xfl::DIRICHLET);
        if (plane.nWings() > 0) {
            polar->setReferenceDim(xfl::PROJECTED);
            polar->setReferenceArea(plane.projectedArea());
            polar->setReferenceSpanLength(plane.projectedSpan());
            polar->setReferenceChordLength(plane.mac());
        }
        polar->setViscous(false);
        polar->setVortonWake(false);
        if (analysis_options.wake_streamwise_panels)
            polar->setNXWakePanel4(analysis_options.wake_streamwise_panels);
        polar->setVelocity(analysis_options.speed);
        polar->setBetaSpec(0);
        Objects3d::insertPlanePolar(polar);

        PanelAnalysis::setMaxThreadCount(execution.threads);
        PanelAnalysis::setDoublePrecision(true);
        if (!PanelAnalysis::setOpenBLASThreadOverride(execution.blas_threads))
            throw std::runtime_error("--blas-threads requires an OpenBLAS build");
    }
    PlaneTask task;
    {
        FL5_SCOPE("configure_task");
        task.outputToStdIO(!execution.quiet);
        task.setQuietDiagnostics(execution.quiet);
        task.setKeepOpps(true);
        task.setObjects(&plane, polar);
        task.setBatchedDoubletPotential(analysis_options.batched_doublet);
        task.setComputeDerivatives(false);
        task.setOppList({analysis_options.alpha});
    }

    const auto solver_start = std::chrono::steady_clock::now();
    task.run();
    const auto solver_end = std::chrono::steady_clock::now();
    const double solver_seconds = std::chrono::duration<double>(solver_end - solver_start).count();

    if (task.planeOppList().size() != 1)
        throw std::runtime_error("Expected one fresh operating point");

    const auto *analysis = task.panelAnalysis();
    if (!analysis)
        throw std::runtime_error("Expected a panel analysis");
    const int matrix_size = analysis->matSize();
    const double elem_bytes = PanelAnalysis::bDoublePrecision() ? 8.0 : 4.0;
    const double matrix_memory_mib =
        static_cast<double>(matrix_size) * static_cast<double>(matrix_size) * elem_bytes / 1048576.0;

    const auto *opp = task.planeOppList().front();
    using Clock = std::chrono::steady_clock;
    const auto pressure_start = Clock::now();
    std::string main_data, panel_data;
    {
        FL5_SCOPE("export_pressure");
        opp->exportMainDataToString(&plane, main_data, xfl::TXT, " ");
        opp->exportPanel3DataToString(&plane, polar, xfl::TXT, " ", panel_data);
        std::ofstream pressure(output / "pressure.txt");
        pressure << main_data << panel_data;
        pressure.close();
        if (!pressure)
            throw std::runtime_error("Could not write pressure export");
    }
    const auto pressure_end = Clock::now();
    auto stl = QString::fromStdString((output / "mesh.stl").string());
    int mesh_result = 0;
    const auto mesh_start = Clock::now();
    FL5_TIMED("export_mesh", mesh_result = io::exportTriMeshToSTL(stl, 1.0, plane.triMesh()));
    const auto mesh_end = Clock::now();
    if (mesh_result < 0)
        throw std::runtime_error("Could not write STL export");

    return simulation_summary(
        solver_seconds,
        actual_triangles,
        pressure_panels,
        matrix_size,
        matrix_memory_mib,
        mesh_hash,
        execution.quiet,
        analysis_options.batched_doublet,
        *opp,
        std::chrono::duration<double>(pressure_end - pressure_start).count(),
        std::chrono::duration<double>(mesh_end - mesh_start).count(),
        *analysis,
        *polar
    );
}

} // namespace flow5_research
