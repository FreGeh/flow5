// Run a single flow5 benchmark in an isolated process.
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
#include "researchprofile.h"
#include <gmsh.h>
#include <api.h>
#include <flow5-io.h>
#include <fl5core.h>
#include <objects3d.h>
#include <planexfl.h>

#include "sphere_geometry.h"
#include "simulation.h"
#include "wing_geometry.h"

namespace {

struct DriverOptions {
    std::string source = "fixture"; // "fixture" or "generated"
    std::string project;
    std::string plane_name;
    std::string geometry = "sphere";
    double radius = 1.0;
    double span = 6.0;
    double chord = 1.0;
    bool thin_surfaces = false;
    Vector3d center{0.0, 0.0, 0.0};
    std::string mesh_policy = "gmsh"; // "gmsh" or "icosahedral"
    int target_triangles = 80;
    std::string method;
    std::string potential_backend = "reference";
    double speed = 20.0;
    double alpha = 0.0;
    bool alpha_specified = false;
    int wake_streamwise_panels = 0;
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
        opts.alpha_specified = true;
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
            else if (arg == "--thin")
                opts.thin_surfaces = true;
            else if (arg == "--span")
                opts.span = std::stod(require_value(i, arg));
            else if (arg == "--chord")
                opts.chord = std::stod(require_value(i, arg));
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
            else if (arg == "--potential-backend")
                opts.potential_backend = require_value(i, arg);
            else if (arg == "--speed")
                opts.speed = std::stod(require_value(i, arg));
            else if (arg == "--alpha") {
                opts.alpha = std::stod(require_value(i, arg));
                opts.alpha_specified = true;
            }
            else if (arg == "--wake-streamwise-panels") {
                opts.wake_streamwise_panels = std::stoi(require_value(i, arg));
                if (opts.wake_streamwise_panels < 1)
                    throw std::runtime_error("Wake panel count must be positive");
            }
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
    if (opts.potential_backend != "reference" && opts.potential_backend != "cpu-batched")
        throw std::runtime_error("Unknown doublet potential backend: " + opts.potential_backend);
    if (!std::isfinite(opts.speed) || opts.speed <= 0.0 || !std::isfinite(opts.alpha))
        throw std::runtime_error("Expected positive finite speed and finite alpha");
    if (opts.threads < 1)
        throw std::runtime_error("Thread limit must be positive");
    if (opts.wake_streamwise_panels && opts.geometry != "wing")
        throw std::runtime_error("Wake discretization is configurable only for wings");
    if (opts.thin_surfaces && opts.geometry != "wing")
        throw std::runtime_error("Thin surfaces are supported only for wings");
    if (opts.geometry == "wing") {
        if (!opts.alpha_specified) opts.alpha = 5.0;
        if (!std::isfinite(opts.span) || !std::isfinite(opts.chord) ||
            opts.span <= 0.0 || opts.chord <= 0.0)
            throw std::runtime_error("Wing span and chord must be positive and finite");
        if (opts.source != "generated" || opts.mesh_policy != "structured" || opts.target_triangles < 32)
            throw std::runtime_error("Wing requires generated structured meshing and at least 32 target triangles");
    } else if (opts.source == "fixture") {
        if (opts.geometry != "sphere")
            throw std::runtime_error("Fixture geometry must be sphere");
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

// Flow5's registries own inserted planes, foils, polars and operating points.
struct FlowSession {
    FlowSession() { gmsh::initialize(); }
    ~FlowSession()
    {
        globals::deleteObjects();
        gmsh::finalize();
    }
};

} // namespace

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);
    try {
        const DriverOptions opts = parse_args(argc, argv);
        FL5_SCOPE(opts.geometry == "wing" ? "wing_driver" : "sphere_driver");
        // Preserve the initialization scope across both geometries.
        const auto session = [&] {
            FL5_SCOPE("initialize_gmsh");
            return FlowSession{};
        }();
        gmsh::option::setNumber("General.Terminal", 0);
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
        } else if (opts.geometry == "wing") {
            FL5_TIMED("generate_geometry",
                plane = flow5_research::build_rectangular_wing(opts.target_triangles, opts.span, opts.chord, opts.thin_surfaces));
        } else {
            FL5_TIMED("generate_geometry",
                plane = flow5_research::build_generated_sphere_plane(
                    opts.mesh_policy, opts.radius, opts.center, opts.target_triangles));
        }

        const auto method = opts.method == "linear" ? xfl::TRILINEAR : xfl::TRIUNIFORM;
        const auto output = std::filesystem::path(opts.output);
        const auto result = flow5_research::run_simulation(
            *plane, opts.thin_surfaces, {method, opts.speed, opts.alpha, opts.potential_backend == "cpu-batched", opts.wake_streamwise_panels},
            {opts.threads, opts.blas_threads, opts.quiet}, output);
        std::ofstream summary(output / "driver_summary.json");
        summary << QJsonDocument(result).toJson().toStdString();
        summary.close();
        if (!summary)
            throw std::runtime_error("Could not write driver_summary.json");
        return 0;
    } catch (const std::exception &error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
