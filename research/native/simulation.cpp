#include <QJsonArray>
#include <iomanip>
#include <locale>
#include <limits>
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
    const flow5::kernels::Selection &kernels,
    const QJsonArray &operating_points,
    double pressure_export_seconds,
    double mesh_export_seconds,
    const PanelAnalysis &analysis,
    const PlanePolar &polar)
{
    const int lu_limit = analysis.effectiveLUThreadLimit();
    const QJsonObject numerical{
        {"precision", PanelAnalysis::bDoublePrecision() ? "double" : "single"},
        {"quadrature_order", Panel3::quadratureOrder()},
        {"integral_method", Panel3::usingNintcheuFataMethod() ? "nintcheu-fata" : "carley"},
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
    QJsonObject summary{
        {"schema_version", 1},
        {"potential_backend", QString::fromStdString(kernels.doublet == "cpu" ? "reference" : kernels.doublet)},
        {"kernels", QJsonObject{
            {"doublet", QString::fromStdString(kernels.doublet)},
            {"source", QString::fromStdString(kernels.source)},
            {"quadrature", QString::fromStdString(kernels.quadrature)},
        }},
        {"aerodynamics", operating_points.first().toObject()["aerodynamics"]},
        {"operating_points", operating_points},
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
    if (kernels.quadrature == "qant-sdk")
    {
        const auto &sdk = flow5::kernels::qantSdkInfo();
        summary["qant_sdk"] = QJsonObject{
            {"version", QString::fromStdString(sdk.version)},
            {"backend", QString::fromStdString(sdk.backend)},
            {"device_id", sdk.deviceId},
            {"device_serial", QString::fromStdString(sdk.deviceSerial)},
            {"driver", QString::fromStdString(sdk.driver)},
        };
    }
    return summary;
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
    const auto &kernels = analysis_options.kernels;
    if ((kernels.doublet != "cpu" || kernels.source != "cpu" || kernels.quadrature != "cpu") &&
        (thin_surfaces || !analysis_options.double_precision || analysis_options.method != xfl::TRILINEAR))
        throw std::runtime_error("Alternate kernels require thick FP64 TriLinear panels");

    Panel3::setQuadratureOrder(analysis_options.quadrature_order);
    Panel3::setNintcheuFataMethod(analysis_options.nintcheu_fata);
    Panel3::setRFF(analysis_options.far_field);
    FL5_TIMED("prepare_plane", plane.makePlane(!thin_surfaces, false, true));
    const std::string mesh_hash = flow5_research::compute_trimesh_hash(plane.triMesh());
    const int actual_triangles = plane.triMesh().nPanels();
    FL5_OBSERVE(
        if (researchprofile::kernelPairs()) {
            const int limit = researchprofile::kernelReference() ? 80 : 5120;
            if (!analysis_options.double_precision || thin_surfaces || analysis_options.method != xfl::TRILINEAR ||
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
        polar->setTotalWakeLengthFactor(analysis_options.wake_length);
        polar->setWakePanelFactor(analysis_options.wake_growth);
        if (analysis_options.wake_streamwise_panels)
            polar->setNXWakePanel4(analysis_options.wake_streamwise_panels);
        polar->setVelocity(analysis_options.speed);
        polar->setBetaSpec(0);
        Objects3d::insertPlanePolar(polar);

        PanelAnalysis::setMaxThreadCount(execution.threads);
        PanelAnalysis::setDoublePrecision(analysis_options.double_precision);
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
        task.setKernels(kernels);
        task.setComputeDerivatives(false);
        task.setOppList(analysis_options.alphas);
    }

    const auto solver_start = std::chrono::steady_clock::now();
    task.run();
    const auto solver_end = std::chrono::steady_clock::now();
    const double solver_seconds = std::chrono::duration<double>(solver_end - solver_start).count();

    if (task.planeOppList().size() != analysis_options.alphas.size())
        throw std::runtime_error("Solver did not return every requested operating point");

    const auto *analysis = task.panelAnalysis();
    if (!analysis)
        throw std::runtime_error("Expected a panel analysis");
    const int matrix_size = analysis->matSize();
    const double elem_bytes = PanelAnalysis::bDoublePrecision() ? 8.0 : 4.0;
    const double matrix_memory_mib =
        static_cast<double>(matrix_size) * static_cast<double>(matrix_size) * elem_bytes / 1048576.0;

    using Clock = std::chrono::steady_clock;
    const auto pressure_start = Clock::now();
    QJsonArray operating_points;
    for (std::size_t index = 0; index < analysis_options.alphas.size(); ++index) {
        FL5_SCOPE("export_pressure");
        const auto requested_alpha = analysis_options.alphas[index];
        const auto &opps = task.planeOppList();
        const auto match = std::find_if(opps.begin(), opps.end(), [requested_alpha](const PlaneOpp *opp) {
            return std::abs(opp->alpha() - requested_alpha) < 1e-8;
        });
        if (match == opps.end())
            throw std::runtime_error("Missing requested operating point");
        const auto &opp = **match;
        const auto filename = index ? "pressure-" + std::to_string(index) + ".txt" : "pressure.txt";
        std::string main_data, panel_data;
        opp.exportMainDataToString(&plane, main_data, xfl::TXT, " ");
        opp.exportPanel3DataToString(&plane, polar, xfl::TXT, " ", panel_data);
        std::ofstream pressure(output / filename);
        pressure.imbue(std::locale::classic());
        pressure << main_data << panel_data;
        // The upstream strip exporter skips wingtip caps. Their Cp is stored
        // in the same three-values-per-panel operating-point array.
        if (plane.nWings() && !thin_surfaces) {
            pressure << "Wing tips - Cp Coefficients\n" << std::setprecision(10);
            for (const auto &panel : plane.triMesh().panels()) {
                if (!panel.isSidePanel()) continue;
                const int id = panel.index();
                const auto &center = panel.CoG(), &normal = panel.normal();
                const double cp = (opp.Cp(3*id) + opp.Cp(3*id+1) + opp.Cp(3*id+2)) / 3.0;
                pressure << id << ' ' << center.x << ' ' << center.y << ' ' << center.z
                         << ' ' << normal.x << ' ' << normal.y << ' ' << normal.z
                         << ' ' << panel.area() << ' ' << cp << '\n';
            }
        }
        pressure.close();
        if (!pressure) throw std::runtime_error("Could not write pressure export");
        operating_points.append(QJsonObject{
            {"alpha", opp.alpha()},
            {"pressure", QString::fromStdString(filename)},
            {"aerodynamics", QJsonObject{{"cl", opp.aeroForces().CL()}, {"cdi", opp.aeroForces().CDi()}}},
        });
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
        actual_triangles,
        matrix_size,
        matrix_memory_mib,
        mesh_hash,
        execution.quiet,
        kernels,
        operating_points,
        std::chrono::duration<double>(pressure_end - pressure_start).count(),
        std::chrono::duration<double>(mesh_end - mesh_start).count(),
        *analysis,
        *polar
    );
}

} // namespace flow5_research
