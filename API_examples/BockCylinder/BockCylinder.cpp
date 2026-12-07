#include "ContinuousGalerkin.h"

#include <gaussquadrature.h>
#include <matrix.h>
#include <p3linanalysis.h>
#include <planepolar.h>

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdlib>
#include <iomanip>
#include <iostream>
#include <limits>
#include <numbers>
#include <stdexcept>
#include <string>
#include <vector>

namespace {
constexpr double radius = 1.0;
const Vector3d freestream(1.0, 0.0, 0.0);

std::vector<Triangle3d> cylinderSurface(int sectors, double length, int bands)
{
    auto ringNode = [sectors](int sector, double z) {
        double theta = 2.0 * std::numbers::pi * (sector % sectors) / sectors;
        return Node(radius * std::cos(theta), radius * std::sin(theta), z);
    };

    std::vector<Triangle3d> triangles;
    for (int i = 0; i < sectors; ++i) {
        for (int j = 0; j < bands; ++j) {
            double z0 = length * (double(j) / bands - 0.5);
            double z1 = length * (double(j + 1) / bands - 0.5);
            Node a = ringNode(i, z0), b = ringNode(i + 1, z0);
            Node c = ringNode(i + 1, z1), d = ringNode(i, z1);
            triangles.emplace_back(a, b, c);
            triangles.emplace_back(a, c, d);
        }
        double end = length / 2.0;
        triangles.emplace_back(Node(0, 0, end), ringNode(i, end), ringNode(i + 1, end));
        triangles.emplace_back(Node(0, 0, -end), ringNode(i + 1, -end), ringNode(i, -end));
    }
    return triangles;
}

// Expose the protected solve and pressure stages normally driven by PlaneTask.
class CylinderAnalysis : public P3LinAnalysis {
public:
    using PanelAnalysis::LUfactorize;
    using PanelAnalysis::backSubRHS;
    bool matrixFailed() const { return m_bMatrixError; }
    const std::vector<double> &doubletMatrix() const { return m_aijd; }

    void makeSourceRHS(std::vector<double> &rhs)
    {
        makeSourceStrengths(freestream);
        sourceToRHS(m_Sigma, rhs); // flow5 stores -B in the source matrix
    }

    const std::vector<double> &surfacePressure(const std::vector<double> &mu)
    {
        // Unit x flow uses only the first velocity field. The allocated y/z
        // buffers contain zeros and satisfy flow5's three-field interface.
        makeLocalVelocities(mu, m_vRHS, m_wRHS, m_uVLocal, m_vVLocal, m_wVLocal, freestream);
        std::vector<Vector3d> wind(nPanels(), freestream);
        computeOnBodyCp(freestream.norm(), wind, m_uVLocal, m_Cp);
        return m_Cp;
    }
};

using Clock = std::chrono::steady_clock;
void reportTime(const char *stage, Clock::time_point &start)
{
    auto end = Clock::now();
    std::cout << stage << "_ms=" << std::chrono::duration<double, std::milli>(end - start).count() << '\n';
    start = Clock::now();
}

double relativeResidual(const std::vector<double> &matrixC, const std::vector<double> &mu,
                        const std::vector<double> &rhs)
{
    int n = int(rhs.size());
    std::vector<double> product(n);
    matrix::matVecMultLapack(matrixC.data(), mu.data(), product.data(), n, n, 1);
    double error2 = 0, rhs2 = 0;
    for (int i = 0; i < n; ++i) {
        double error = product[i] - rhs[i];
        error2 += error * error;
        rhs2 += rhs[i] * rhs[i];
    }
    return std::sqrt(error2 / rhs2);
}

bool verifyPressure(const TriMesh &mesh, const std::vector<double> &cp, int sectors, bool sweep)
{
    if (!std::all_of(cp.begin(), cp.end(), [](double x) { return std::isfinite(x); }))
        throw std::runtime_error("Non-finite surface pressure");

    double error2 = 0, maxError = 0;
    double minCp = std::numeric_limits<double>::infinity(), maxCp = -minCp;
    std::vector<double> speed(sectors);
    int samples = 0;
    for (const Node &node : mesh.nodes()) {
        if (std::abs(node.z) > 1e-10) continue;
        int panel = node.triangleIndex(0);
        int vertex = mesh.panelAt(panel).vertexIndex(node.index());
        double computed = cp.at(3 * panel + vertex);
        minCp = std::min(minCp, computed);
        maxCp = std::max(maxCp, computed);
        double theta = std::atan2(node.y, node.x);
        int sector = int(std::lround(theta * sectors / (2 * std::numbers::pi)));
        speed.at((sector + sectors) % sectors) = std::sqrt(std::max(0.0, 1.0 - computed));
        double sine = node.y / radius;
        double exact = 1.0 - 4.0 * sine * sine; // infinite cylinder in crossflow
        double error = computed - exact;
        error2 += error * error;
        maxError = std::max(maxError, std::abs(error));
        ++samples;
    }
    if (samples != sectors) throw std::runtime_error("Incomplete midspan ring");
    double rms = std::sqrt(error2 / samples);
    std::cout << "midspan_samples=" << samples << " Cp_min=" << minCp
              << " Cp_max=" << maxCp << " Cp_rms_error=" << rms
              << " Cp_max_error=" << maxError << '\n';
    if (sweep) {
        // Integrate squared speed error on the unit-circle arcs using
        // three-point Gauss quadrature and linear interpolation of nodal speeds.
        GaussQuadrature quadrature(3);
        quadrature.hardcodeWeigths();
        const double step = 2 * std::numbers::pi / sectors;
        double integral = 0;
        for (int i = 0; i < sectors; ++i) {
            for (int q = 0; q < quadrature.order(); ++q) {
                double t = quadrature.xrel(q);
                double numerical = std::lerp(speed[i], speed[(i + 1) % sectors], t);
                double exact = 2 * std::abs(std::sin((i + t) * step));
                double error = numerical - exact;
                integral += quadrature.weight(q) * error * error * step;
            }
        }
        std::cout << "midspan_speed_l2=" << std::scientific << std::sqrt(integral) << '\n';
    }
    return sweep || (rms < 0.05 && maxError < 0.1);
}
} // namespace

int main(int argc, char **argv)
try {
    if (argc == 2 && std::string(argv[1]) == "--check") {
        verifyContinuousGalerkin();
        return 0;
    }
    if (argc < 1 || argc > 4)
        throw std::runtime_error("Usage: BockCylinder [p21|p20|p11|p10|baseline [sectors length_m]]");
    // Preserve the original two-argument baseline sweep.
    const std::string mode = argc == 3 ? "baseline" : argc > 1 ? argv[1] : "p21";
    if (mode != "baseline" && mode != "p10" && mode != "p11" && mode != "p20" && mode != "p21")
        throw std::runtime_error("Unknown Galerkin mode");
    const bool sweep = argc >= 3;
    const int sectors = sweep ? std::stoi(argv[argc - 2]) : 32;
    const double length = sweep ? std::stod(argv[argc - 1]) : 24.0;
    if (sectors < 8 || sectors > 128 || sectors % 4 || !std::isfinite(length) || length <= 0)
        throw std::runtime_error("Use 8–128 sectors in multiples of four and a positive length.");

    std::cout << std::fixed << std::setprecision(6);
    auto start = Clock::now();

    // 1. Extrude Bock's 32-sided circle along z and cap both ends.
    // Uniform flow along x gives crossflow over the closed cylinder.
    const char *bandSetting = std::getenv("BOCK_BANDS");
    const int bands = bandSetting ? std::stoi(bandSetting) : 12;
    if (bands != 4 && bands != 12) throw std::runtime_error("BOCK_BANDS must be 4 or 12");
    const auto triangles = cylinderSurface(sectors, length, bands);
    reportTime("geometry", start);

    // 2. Convert the triangles into flow5 panels and connect shared mesh nodes.
    // Compute nodal normals for the surface pressure calculation.
    TriMesh mesh;
    std::string meshLog;
    mesh.makeMeshFromTriangles(triangles, 0, xfl::FUSESURFACE, meshLog, "");
    if (mesh.nPanels() != int(triangles.size())) throw std::runtime_error(meshLog);
    mesh.connectNodes();
    mesh.makeNodeNormals();
    reportTime("discretization", start);

    // 3. Set the interior perturbation potential to zero (Morino Dirichlet condition).
    PlanePolar polar;
    polar.setType(xfl::T1POLAR);
    polar.setVelocity(freestream.norm());
    polar.setAnalysisMethod(xfl::TRILINEAR);
    polar.setBoundaryCondition(xfl::DIRICHLET);
    polar.setThinSurfaces(false);
    polar.setViscous(false);
    Panel3::setQuadratureOrder(5);
    Panel3::setNintcheuFataMethod(true);
    Panel3::setRFF(std::numeric_limits<double>::infinity());
    PanelAnalysis::setMaxThreadCount(1);
    PanelAnalysis::setDoublePrecision(true);
    if (mode != "baseline") {
        runContinuousGalerkin(mesh, polar, freestream, mode[1] - '0', mode[2] - '0');
        return 0;
    }
    CylinderAnalysis solver;
    solver.setTriMesh(mesh);
    if (!solver.initializeAnalysis(&polar, 1)) throw std::runtime_error("Solver allocation failed");
    std::vector<double> rhs(solver.matSize());
    std::cout << "panels=" << mesh.nPanels() << " nodes=" << mesh.nNodes()
              << " doublet_dofs=" << solver.matSize() << '\n';
    reportTime("setup", start);

    // 4. Assemble C and -B by testing the panel potentials with linear basis functions.
    // Evaluate the inner integrals analytically and use seven-point Gaussian
    // quadrature on each test triangle. Form rhs = -B sigma from the normal inflow.
    solver.makeInfluenceMatrix();
    if (solver.matrixFailed()) throw std::runtime_error("Doublet assembly failed");
    reportTime("doublet_matrix", start);
    solver.makeSourceInfluenceMatrix();
    reportTime("source_matrix", start);
    solver.makeSourceRHS(rhs);
    reportTime("source_rhs", start);

    // 5. Solve C mu = rhs for the doublet coefficients using pivoted LU.
    // Keep a copy of C for the residual check because factorization overwrites it.
    const auto matrixC = solver.doubletMatrix();
    auto mu = rhs;
    start = Clock::now();
    if (!solver.LUfactorize()) throw std::runtime_error("LU factorization failed");
    reportTime("lu", start);
    if (!solver.backSubRHS(mu)) throw std::runtime_error("Back substitution failed");
    reportTime("back_substitution", start);

    // 6. Reconstruct the tangential velocity from the nodal doublet gradient
    // and freestream. Convert it to pressure using Bernoulli's equation.
    const auto &cp = solver.surfacePressure(mu);
    reportTime("surface_pressure", start);

    // 7. Check the linear residual and compare midspan Cp with the analytical
    // infinite-cylinder solution, where the finite cylinder's end effects are smallest.
    double residual = relativeResidual(matrixC, mu, rhs);
    std::cout << "relative_linear_residual=" << std::scientific << residual << std::fixed << '\n';
    if (!(residual < 1e-10)) throw std::runtime_error("Linear residual outside tolerance");
    if (!verifyPressure(mesh, cp, sectors, sweep)) throw std::runtime_error("Midspan Cp outside tolerance");
    return 0;
} catch (const std::exception &e) {
    std::cerr << "BockCylinder: " << e.what() << '\n';
    return 1;
}
