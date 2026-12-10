// Run a project-backed sphere using the public flow5 API (see PlaneRun4).
#include <filesystem>
#include <fstream>
#include <iostream>
#include <stdexcept>

#include <QCoreApplication>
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

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);
    if (argc != 8) {
        std::cerr << "Usage: sphere-native PROJECT PLANE METHOD SPEED ALPHA THREADS OUTPUT\n";
        return 2;
    }
    try {
        FL5_SCOPE("sphere_driver");
        std::string log;
        FL5_TIMED("initialize_gmsh",
            gmsh::initialize();
            gmsh::option::setNumber("General.Terminal", 0));
        std::cout << fl5::versionName(true) << std::endl;
        bool loaded;
        FL5_TIMED("load_project", loaded = io::loadProject(argv[1], log));
        if (!loaded)
            throw std::runtime_error(log);
        PlaneXfl *plane = nullptr;
        for (int i = 0; i < Objects3d::nPlanes(); ++i) {
            auto *candidate = dynamic_cast<PlaneXfl *>(Objects3d::planeAt(i));
            if (candidate && candidate->name() == argv[2]) {
                plane = candidate;
                break;
            }
        }
        if (!plane)
            throw std::runtime_error("Sphere plane missing from project");

        FL5_TIMED("prepare_plane", plane->makePlane(true, false, true));
        PlanePolar *polar;
        {
            FL5_SCOPE("configure_analysis");
            polar = new PlanePolar;
            polar->setName("benchmark");
            polar->setPlaneName(plane->name());
            polar->setType(xfl::T1POLAR);
            const std::string method(argv[3]);
            if (method != "linear" && method != "uniform")
                throw std::runtime_error("Unknown triangle method");
            polar->setAnalysisMethod(method == "linear" ? xfl::TRILINEAR : xfl::TRIUNIFORM);
            polar->setThinSurfaces(false);
            polar->setViscous(false);
            polar->setVortonWake(false);
            polar->setVelocity(std::stod(argv[4]));
            polar->setBetaSpec(0);
            Objects3d::insertPlanePolar(polar);

            PanelAnalysis::setMaxThreadCount(std::stoi(argv[6]));
            PanelAnalysis::setDoublePrecision(true);
        }
        PlaneTask task;
        {
            FL5_SCOPE("configure_task");
            task.outputToStdIO(true);
            task.setKeepOpps(true);
            task.setObjects(plane, polar);
            task.setComputeDerivatives(false);
            task.setOppList({std::stod(argv[5])});
        }
        task.run();
        if (task.planeOppList().size() != 1)
            throw std::runtime_error("Expected one fresh operating point");

        const auto *opp = task.planeOppList().front();
        std::filesystem::path output(argv[7]);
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
        auto stl = QString::fromStdString((output / "mesh.stl").string());
        int mesh_result;
        FL5_TIMED("export_mesh", mesh_result = io::exportTriMeshToSTL(stl, 1.0, plane->triMesh()));
        if (mesh_result < 0)
            std::cerr << "Could not write STL export\n";
        return 0;
    } catch (const std::exception &error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
