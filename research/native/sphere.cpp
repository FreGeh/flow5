// Run a fixture-backed or generated parametrized sphere using the public flow5 API.
#include <chrono>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

#include <QCoreApplication>
#include <QJsonDocument>
#include <QJsonObject>
#include "researchprofile.h"
#include <gmsh.h>
#include <api.h>
#include <flow5-io.h>
#include <fl5core.h>
#include <objects3d.h>
#include <panelanalysis.h>
#include <planeopp.h>
#include <planepolar.h>
#include <planetask.h>
#include <planexfl.h>

#include "sphere_geometry.h"

namespace {

struct DriverOptions {
    std::string source = "fixture"; // "fixture" or "generated"
    std::string project;
    std::string plane_name;
    std::string geometry = "sphere";
    double radius = 1.0;
    Vector3d center{0.0, 0.0, 0.0};
    std::string mesh_policy = "gmsh"; // "gmsh" or "icosahedral"
    int target_triangles = 80;
    std::string method;
    double speed = 20.0;
    double alpha = 0.0;
    int threads = 1;
    int blas_threads = 0;
    std::string output;
    bool quiet = false;
};

Vector3d parse_center(const std::string &text)
{
    std::stringstream stream(text);
    std::string item;
    std::vector<double> values;
    while (std::getline(stream, item, ',')) {
        values.push_back(std::stod(item));
    }
    if (values.size() != 3)
        throw std::runtime_error("Expected center as x,y,z");
    for (double value : values) {
        if (!std::isfinite(value))
            throw std::runtime_error("Center coordinates must be finite");
    }
    return Vector3d(values[0], values[1], values[2]);
}

DriverOptions parse_args(int argc, char **argv)
{
    DriverOptions opts;
    if (argc == 8 && argv[1][0] != '-') {
        opts.source = "fixture";
        opts.project = argv[1];
        opts.plane_name = argv[2];
        opts.method = argv[3];
        opts.speed = std::stod(argv[4]);
        opts.alpha = std::stod(argv[5]);
        opts.threads = std::stoi(argv[6]);
        opts.output = argv[7];
    } else {
        auto require_value = [&](int &i, const std::string &flag) -> std::string {
            if (i + 1 >= argc)
                throw std::runtime_error("Missing value for " + flag);
            return argv[++i];
        };

        for (int i = 1; i < argc; ++i) {
            const std::string arg = argv[i];
            if (arg == "--source")
                opts.source = require_value(i, arg);
            else if (arg == "--project")
                opts.project = require_value(i, arg);
            else if (arg == "--plane")
                opts.plane_name = require_value(i, arg);
            else if (arg == "--geometry")
                opts.geometry = require_value(i, arg);
            else if (arg == "--radius")
                opts.radius = std::stod(require_value(i, arg));
            else if (arg == "--center")
                opts.center = parse_center(require_value(i, arg));
            else if (arg == "--mesh-policy")
                opts.mesh_policy = require_value(i, arg);
            else if (arg == "--target-triangles")
                opts.target_triangles = std::stoi(require_value(i, arg));
            else if (arg == "--method")
                opts.method = require_value(i, arg);
            else if (arg == "--speed")
                opts.speed = std::stod(require_value(i, arg));
            else if (arg == "--alpha")
                opts.alpha = std::stod(require_value(i, arg));
            else if (arg == "--threads")
                opts.threads = std::stoi(require_value(i, arg));
            else if (arg == "--blas-threads") {
                opts.blas_threads = std::stoi(require_value(i, arg));
                if (opts.blas_threads < 1)
                    throw std::runtime_error("BLAS thread limit must be positive");
            }
            else if (arg == "--output")
                opts.output = require_value(i, arg);
            else if (arg == "--quiet")
                opts.quiet = true;
            else
                throw std::runtime_error("Unknown option: " + arg);
        }
    }

    if (opts.output.empty() || opts.method.empty())
        throw std::runtime_error("Missing required --method or --output");
    if (opts.method != "linear" && opts.method != "uniform")
        throw std::runtime_error("Unknown triangle method: " + opts.method);
    if (!std::isfinite(opts.speed) || opts.speed <= 0.0 || !std::isfinite(opts.alpha))
        throw std::runtime_error("Expected positive finite speed and finite alpha");
    if (opts.threads < 1)
        throw std::runtime_error("Thread limit must be positive");
    if (opts.source == "fixture") {
        if (opts.project.empty() || opts.plane_name.empty())
            throw std::runtime_error("Fixture source requires --project and --plane");
    } else if (opts.source == "generated") {
        if (opts.geometry != "sphere")
            throw std::runtime_error("Unsupported generated geometry: " + opts.geometry);
        if (!std::isfinite(opts.radius) || opts.radius <= 0.0)
            throw std::runtime_error("Sphere radius must be positive and finite");
        if (opts.target_triangles < 20)
            throw std::runtime_error("Sphere target triangles must be at least 20");
        if (opts.mesh_policy != "gmsh" && opts.mesh_policy != "icosahedral")
            throw std::runtime_error("Unknown mesh policy: " + opts.mesh_policy);
    } else {
        throw std::runtime_error("Unknown source: " + opts.source);
    }
    return opts;
}

void write_driver_summary(
    const std::filesystem::path &path,
    double solver_seconds,
    int actual_triangles,
    int matrix_size,
    double matrix_memory_mib,
    const std::string &mesh_hash,
    bool quiet_solver,
    double pressure_export_seconds,
    double mesh_export_seconds,
    const PanelAnalysis &analysis,
    const PlanePolar &polar)
{
    std::ofstream out(path);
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
        {"assembly_threads", analysis.assemblyThreadCount()},
        {"lu_thread_limit", lu_limit > 0 ? QJsonValue(lu_limit) : QJsonValue(QJsonValue::Null)},
    };
    const QJsonObject summary{
        {"solver_seconds", solver_seconds},
        {"pressure_export_seconds", pressure_export_seconds},
        {"mesh_export_seconds", mesh_export_seconds},
        {"actual_triangles", actual_triangles},
        {"matrix_size", matrix_size},
        {"influence_matrix_memory_mib", matrix_memory_mib},
        {"mesh_hash", QString::fromStdString(mesh_hash)},
        {"quiet_solver", quiet_solver},
        {"numerical_settings", numerical},
    };
    out << QJsonDocument(summary).toJson().toStdString();
    out.close();
    if (!out)
        throw std::runtime_error("Could not write driver_summary.json");
}

} // namespace

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);
    try {
        const DriverOptions opts = parse_args(argc, argv);
        FL5_SCOPE("sphere_driver");
        FL5_TIMED("initialize_gmsh",
            gmsh::initialize();
            gmsh::option::setNumber("General.Terminal", 0));
        std::cout << fl5::versionName(true) << std::endl;

        PlaneXfl *plane = nullptr;
        if (opts.source == "fixture") {
            std::string log;
            bool loaded = false;
            FL5_TIMED("load_project", loaded = io::loadProject(opts.project, log));
            if (!loaded)
                throw std::runtime_error(log);
            for (int i = 0; i < Objects3d::nPlanes(); ++i) {
                auto *candidate = dynamic_cast<PlaneXfl *>(Objects3d::planeAt(i));
                if (candidate && candidate->name() == opts.plane_name) {
                    plane = candidate;
                    break;
                }
            }
            if (!plane)
                throw std::runtime_error("Sphere plane missing from project");
        } else {
            FL5_TIMED("generate_geometry",
                plane = flow5_research::build_generated_sphere_plane(
                    opts.mesh_policy, opts.radius, opts.center, opts.target_triangles));
        }

        FL5_TIMED("prepare_plane", plane->makePlane(true, false, true));
        const std::string mesh_hash = flow5_research::compute_trimesh_hash(plane->triMesh());
        const int actual_triangles = plane->triMesh().nPanels();

        PlanePolar *polar = nullptr;
        {
            FL5_SCOPE("configure_analysis");
            polar = new PlanePolar;
            polar->setName("benchmark");
            polar->setPlaneName(plane->name());
            polar->setType(xfl::T1POLAR);
            polar->setAnalysisMethod(opts.method == "linear" ? xfl::TRILINEAR : xfl::TRIUNIFORM);
            polar->setThinSurfaces(false);
            polar->setViscous(false);
            polar->setVortonWake(false);
            polar->setVelocity(opts.speed);
            polar->setBetaSpec(0);
            Objects3d::insertPlanePolar(polar);

            PanelAnalysis::setMaxThreadCount(opts.threads);
            PanelAnalysis::setDoublePrecision(true);
            if (!PanelAnalysis::setOpenBLASThreadOverride(opts.blas_threads))
                throw std::runtime_error("--blas-threads requires an OpenBLAS build");
        }
        PlaneTask task;
        {
            FL5_SCOPE("configure_task");
            task.outputToStdIO(!opts.quiet);
            task.setQuietDiagnostics(opts.quiet);
            task.setKeepOpps(true);
            task.setObjects(plane, polar);
            task.setComputeDerivatives(false);
            task.setOppList({opts.alpha});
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
        std::filesystem::path output(opts.output);
        using Clock = std::chrono::steady_clock;
        const auto pressure_start = Clock::now();
        std::string main_data, panel_data;
        {
            FL5_SCOPE("export_pressure");
            opp->exportMainDataToString(plane, main_data, xfl::TXT, " ");
            opp->exportPanel3DataToString(plane, polar, xfl::TXT, " ", panel_data);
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
        FL5_TIMED("export_mesh", mesh_result = io::exportTriMeshToSTL(stl, 1.0, plane->triMesh()));
        const auto mesh_end = Clock::now();
        if (mesh_result < 0)
            throw std::runtime_error("Could not write STL export");

        write_driver_summary(
            output / "driver_summary.json",
            solver_seconds,
            actual_triangles,
            matrix_size,
            matrix_memory_mib,
            mesh_hash,
            opts.quiet,
            std::chrono::duration<double>(pressure_end - pressure_start).count(),
            std::chrono::duration<double>(mesh_end - mesh_start).count(),
            *analysis,
            *polar
        );
        return 0;
    } catch (const std::exception &error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
