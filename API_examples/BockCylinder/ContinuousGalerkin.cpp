#include "ContinuousGalerkin.h"

#include <gaussquadrature.h>
#include <matrix.h>
#include <p3linanalysis.h>
#include <planepolar.h>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdlib>
#include <iomanip>
#include <iostream>
#include <map>
#include <numbers>
#include <stdexcept>
#include <vector>

namespace {
using Dofs = std::array<int, 6>;
constexpr double pi = std::numbers::pi;

void require(bool condition, const char *message)
{
    if (!condition) throw std::runtime_error(message);
}

struct Connectivity {
    std::vector<Dofs> panel;
    int size;

    Connectivity(const TriMesh &mesh, int degree) : panel(mesh.nPanels()), size(mesh.nNodes())
    {
        std::map<std::pair<int, int>, int> edges;
        for (int i = 0; i < mesh.nPanels(); ++i) {
            auto &ids = panel[i];
            for (int j = 0; j < 3; ++j) ids[j] = mesh.panelAt(i).nodeIndex(j);
            if (degree == 2) {
                for (int j = 0; j < 3; ++j) {
                    auto key = std::minmax(ids[j], ids[(j + 1) % 3]);
                    auto [entry, inserted] = edges.try_emplace(key, size);
                    size += inserted;
                    ids[3 + j] = entry->second;
                }
            }
        }
    }
};

void scatterBlock(std::vector<double> &matrix, int width, const Dofs &rows,
                  const Dofs &cols, int nr, int nc, const double *local)
{
    for (int i = 0; i < nr; ++i)
        for (int j = 0; j < nc; ++j)
            matrix[size_t(rows[i]) * width + cols[j]] += local[i * nc + j];
}

// Reuse flow5's dense matrix allocation and pivoted LAPACK solve.
class DenseSolve : public P3LinAnalysis {
public:
    explicit DenseSolve(const PlanePolar &polar) { PanelAnalysis::initializeAnalysis(&polar, 0); }
    int matSize() const override { return size; }
    std::vector<double> &reset(int n)
    {
        size = n;
        require(allocateMatrix(n), "Dense matrix allocation failed");
        return m_aijd;
    }

    double solve(std::vector<double> &rhs)
    {
        const auto original = m_aijd;
        const auto target = rhs;
        require(LUfactorize() && backSubRHS(rhs), "Dense solve failed");
        std::vector<double> product(size);
        matrix::matVecMultLapack(original.data(), rhs.data(), product.data(), size, size, 1);
        double error2 = 0, target2 = 0;
        for (int i = 0; i < size; ++i) {
            error2 += std::pow(product[i] - target[i], 2);
            target2 += target[i] * target[i];
        }
        const double residual = std::sqrt(error2 / (target2 > 0 ? target2 : 1));
        require(residual < 1e-10, "Dense solve residual exceeds tolerance");
        return residual;
    }

private:
    int size = 0;
};

std::vector<double> sourceStrengths(const TriMesh &mesh, const Connectivity &vertices,
                                    const Vector3d &wind, int degree, DenseSolve &solver)
{
    std::vector<double> sigma(degree == 0 ? mesh.nPanels() : vertices.size);
    if (degree == 0) {
        for (int j = 0; j < mesh.nPanels(); ++j)
            sigma[j] = solver.sourceStrength(mesh.panelAt(j).normal(), wind);
        return sigma;
    }

    // L2 projection: solve M sigma = f using the exact P1 triangle mass matrix.
    auto &mass = solver.reset(vertices.size);
    for (int j = 0; j < mesh.nPanels(); ++j) {
        const auto &panel = mesh.panelAt(j);
        const auto &ids = vertices.panel[j];
        const double strength = solver.sourceStrength(panel.normal(), wind);
        for (int a = 0; a < 3; ++a) {
            sigma[ids[a]] += panel.area() * strength / 3;
            for (int b = 0; b < 3; ++b)
                mass[size_t(ids[a]) * vertices.size + ids[b]] += panel.area() * (1 + (a == b)) / 12;
        }
    }
    solver.solve(sigma);
    return sigma;
}

Vector3d position(const Panel3 &panel, const double *lambda)
{
    return panel.vertexAt(0) * lambda[0] + panel.vertexAt(1) * lambda[1]
         + panel.vertexAt(2) * lambda[2];
}

double surfaceSpeed(const Panel3 &panel, int degree, const double *lambda,
                    const double *mu, const Vector3d &wind)
{
    const auto tangent = wind - panel.normal() * wind.dot(panel.normal());
    const auto velocity = tangent - panel.doubletSurfaceGradient(degree, lambda, mu) * (4 * pi);
    return velocity.norm() / wind.norm();
}

void reportPressure(const TriMesh &mesh, const Connectivity &dofs, int degree,
                    const std::vector<double> &mu, const Vector3d &wind)
{
    GaussQuadrature rule(3);
    rule.hardcodeWeigths();
    const bool profile = std::getenv("BOCK_PROFILE") != nullptr;
    double error2 = 0, arc = 0;
    for (int i = 0; i < mesh.nPanels(); ++i) {
        const auto &panel = mesh.panelAt(i);
        for (int j = 0; j < 3; ++j) {
            int k = (j + 1) % 3;
            const auto &a = panel.vertexAt(j);
            const auto &b = panel.vertexAt(k);
            if (std::abs(a.z) > 1e-12 || std::abs(b.z) > 1e-12) continue;
            const double theta = std::atan2(a.y, a.x);
            const double angle = std::remainder(std::atan2(b.y, b.x) - theta, 2 * pi);
            double local[6];
            for (int m = 0; m < (degree == 2 ? 6 : 3); ++m)
                local[m] = mu[dofs.panel[i][m]];
            for (int q = 0; q < rule.order(); ++q) {
                const double t = rule.xrel(q);
                double lambda[3] = {};
                lambda[j] = 1 - t;
                lambda[k] = t;
                const double speed = surfaceSpeed(panel, degree, lambda, local, wind);
                const double cp = 1 - speed * speed;
                const double sine = std::sin(theta + t * angle);
                const double exactCp = 1 - 4 * sine * sine;
                const double weight = rule.weight(q) * std::abs(angle) / 2;
                if (profile)
                    std::cout << "profile," << std::defaultfloat << std::setprecision(16)
                              << theta + t * angle << ',' << cp << ',' << rule.weight(q)
                              << ',' << (panel.CoG().z > 0 ? 1 : -1) << '\n';
                error2 += weight * std::pow(cp - exactCp, 2);
                arc += weight;
            }
        }
    }
    require(std::abs(arc - 2 * pi) < 1e-6 && std::isfinite(error2), "Invalid midspan pressure");
    std::cout << "midspan_Cp_rms_error=" << std::sqrt(error2 / arc) << '\n';
}
} // namespace

void runContinuousGalerkin(const TriMesh &mesh, const PlanePolar &polar,
                           const Vector3d &wind, int doubletDegree, int sourceDegree)
{
    const Connectivity vertices(mesh, 1);
    const Connectivity doubletDofs(mesh, doubletDegree);
    DenseSolve solver(polar);
    const auto sigma = sourceStrengths(mesh, vertices, wind, sourceDegree, solver);
    const int n = doubletDofs.size, nSource = int(sigma.size());
    const int nd = doubletDegree == 2 ? 6 : 3, ns = sourceDegree == 1 ? 3 : 1;
    auto &C = solver.reset(n);
    std::vector<double> B(size_t(n) * nSource);
    const GQTriangle rule(8);

    // Integrate local blocks, then scatter with the Boolean DOF maps.
    for (int i = 0; i < mesh.nPanels(); ++i) {
        const auto &test = mesh.panelAt(i);
        for (int j = 0; j < mesh.nPanels(); ++j) {
            double c[36] = {}, b[18] = {};
            for (size_t q = 0; q < rule.points().size(); ++q) {
                const auto &point = rule.points()[q];
                const double lambda[] = {1 - point.x - point.y, point.x, point.y};
                double testBasis[6], doublets[6], sources[3];
                Panel3::lagrangeBasis(doubletDegree, lambda, testBasis);
                mesh.panelAt(j).polynomialPotentials(position(test, lambda), i == j,
                                                     doubletDegree, sourceDegree, doublets, sources);
                for (int a = 0; a < nd; ++a) {
                    const double weight = testBasis[a] * test.area() * rule.weights()[q];
                    for (int k = 0; k < nd; ++k) c[a * nd + k] += weight * doublets[k];
                    for (int k = 0; k < ns; ++k) b[a * ns + k] += weight * sources[k];
                }
            }
            scatterBlock(C, n, doubletDofs.panel[i], doubletDofs.panel[j], nd, nd, c);
            const Dofs sourceIds = sourceDegree == 1 ? vertices.panel[j] : Dofs{j};
            scatterBlock(B, nSource, doubletDofs.panel[i], sourceIds, nd, ns, b);
        }
    }
    std::vector<double> mu(n);
    // B stores the source potential in flow5's kernel convention.
    matrix::matVecMultLapack(B.data(), sigma.data(), mu.data(), n, nSource, 1);
    for (double &value : mu) value = -value;
    const double residual = solver.solve(mu);
    std::cout << "doublet_dofs=" << n << " source_dofs=" << nSource
              << " relative_linear_residual=" << std::scientific << residual << std::fixed << '\n';
    reportPressure(mesh, doubletDofs, doubletDegree, mu, wind);
}

void verifyContinuousGalerkin()
{
    constexpr double interpolationNodes[][3] = {
        {1, 0, 0}, {0, 1, 0}, {0, 0, 1}, {0.5, 0.5, 0}, {0, 0.5, 0.5}, {0.5, 0, 0.5}
    };
    const double lambda[] = {0.2, 0.3, 0.5};
    const Node a(0.0, 0.0, 0.0), b(1.0, 0.0, 0.0), c(0.0, 1.0, 0.0), d(1.0, 1.0, 0.0);
    const Panel3 panel(a, b, c);
    for (int degree : {1, 2}) {
        const int count = degree == 2 ? 6 : 3;
        double values[6];
        for (int i = 0; i < count; ++i) {
            Panel3::lagrangeBasis(degree, interpolationNodes[i], values);
            for (int j = 0; j < count; ++j)
                require(values[j] == (i == j), "Basis interpolation failed");
        }
        Panel3::lagrangeBasis(degree, lambda, values);
        double sum = 0;
        for (int i = 0; i < count; ++i) sum += values[i];
        require(std::abs(sum - 1) < 1e-14, "Basis partition of unity failed");
    }

    double mu[6];
    for (int i = 0; i < 6; ++i) {
        const auto p = position(panel, interpolationNodes[i]);
        mu[i] = p.x * p.x + 2 * p.x * p.y + 3 * p.y;
    }
    const Vector3d expected(2 * (lambda[1] + lambda[2]), 2 * lambda[1] + 3, 0);
    require((panel.doubletSurfaceGradient(2, lambda, mu) - expected).norm() < 1e-14,
            "Quadratic surface gradient failed");

    TriMesh mesh;
    std::string log;
    mesh.makeMeshFromTriangles({Triangle3d(a, b, c), Triangle3d(c, b, d)}, 0, xfl::FUSESURFACE, log, "");
    const double edge0[] = {0, 0.7, 0.3}, edge1[] = {0.3, 0.7, 0};
    for (int degree : {1, 2}) {
        const Connectivity map(mesh, degree);
        double traces[2] = {};
        for (int i = 0; i < 2; ++i) {
            double values[6];
            Panel3::lagrangeBasis(degree, i == 0 ? edge0 : edge1, values);
            for (int j = 0; j < (degree == 2 ? 6 : 3); ++j)
                traces[i] += values[j] * (map.panel[i][j] + 1);
        }
        require(map.size == (degree == 2 ? 9 : 4) && std::abs(traces[0] - traces[1]) < 1e-14,
                "Shared edge continuity failed");
    }

    const double local[] = {1, 2, 3, 4};
    const double another[] = {5, 6, 8, 10};
    std::vector<double> global(4);
    scatterBlock(global, 2, Dofs{1, 0}, Dofs{0, 1}, 2, 2, local);
    scatterBlock(global, 2, Dofs{0, 1}, Dofs{1, 0}, 2, 2, another);
    require(global == std::vector<double>{9, 9, 11, 10}, "Local-to-global accumulation failed");

    // Independent tensor quadrature on a square mapped to the reference triangle.
    const GaussQuadrature rule(10);
    require(!rule.error(), "Reference quadrature unavailable");
    for (const Vector3d field : {Vector3d(0.21, 0.28, 1.3), Vector3d(1.3, 0.2, -0.8),
                                 Vector3d(1.5, 0.3, 0), Vector3d(0.5, 0, 1.3), Vector3d(0, 0, 1.3)}) {
        double analyticC[6], analyticB[3], referenceC[6] = {}, referenceB[3] = {};
        panel.polynomialPotentials(field, false, 2, 1, analyticC, analyticB);
        for (int i = 0; i < rule.order(); ++i) {
            double u = rule.xrel(i);
            for (int j = 0; j < rule.order(); ++j) {
                double v = (1 - u) * rule.xrel(j);
                double l[] = {1 - u - v, u, v}, values[6];
                Panel3::lagrangeBasis(2, l, values);
                double r = (field - position(panel, l)).norm();
                double w = rule.weight(i) * rule.weight(j) * (1 - u);
                for (int k = 0; k < 6; ++k) referenceC[k] -= w * values[k] * field.z / (r * r * r);
                for (int k = 0; k < 3; ++k) referenceB[k] -= w * l[k] / r;
            }
        }
        for (int k = 0; k < 6; ++k)
            require(std::abs(referenceC[k] - analyticC[k]) < 2e-7, "Analytical doublet integral failed");
        for (int k = 0; k < 3; ++k)
            require(std::abs(referenceB[k] - analyticB[k]) < 2e-7, "Analytical source integral failed");
    }

    double trace[6], near[6], sources[3], values[6];
    const auto point = position(panel, lambda);
    panel.polynomialPotentials(point, true, 2, 1, trace, sources);
    // Split the self triangle at the field point. In each subtriangle the
    // Duffy radial Jacobian cancels the 1/R singularity exactly.
    double referenceSelf[3] = {};
    for (int i = 0; i < 3; ++i) {
        const int j = (i + 1) % 3;
        const Vector3d a = panel.vertexAt(i) - point, b = panel.vertexAt(j) - point;
        const double jacobian = (a * b).norm();
        for (int part = 0; part < 8; ++part)
            for (int q = 0; q < rule.order(); ++q) {
                const double t = (part + rule.xrel(q)) / 8;
                const double w = rule.weight(q) * jacobian / (8 * (a * (1 - t) + b * t).norm());
                for (int k = 0; k < 3; ++k)
                    referenceSelf[k] -= w * (lambda[k] + (k == i ? 1 - t : 0) + (k == j ? t : 0)) / 2;
            }
    }
    for (int i = 0; i < 3; ++i)
        require(std::abs(sources[i] - referenceSelf[i]) < 2e-7, "Analytical self source failed");
    panel.polynomialPotentials(point - panel.normal() * 1e-6, false, 2, 1, near, sources);
    Panel3::lagrangeBasis(2, lambda, values);
    for (int i = 0; i < 6; ++i) {
        require(std::abs(trace[i] - 2 * pi * values[i]) < 1e-13, "Interior trace failed");
        require(std::abs(trace[i] - near[i]) < 1e-4, "Interior limiting value failed");
    }
    std::cout << "Continuous Galerkin mathematical checks passed\n";
}
