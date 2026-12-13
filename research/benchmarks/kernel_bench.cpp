#include <benchmark/benchmark.h>

#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>

#include <panel3.h>

#include <algorithm>
#include <array>
#include <cmath>
#include <iostream>
#include <numbers>
#include <optional>
#include <stdexcept>
#include <vector>

namespace {

constexpr double absoluteTolerance = 5e-14;
constexpr double relativeTolerance = 2e-12;

void require(bool condition, const char *message)
{
    if (!condition) throw std::runtime_error(message);
}

bool close(double actual, double expected)
{
    return std::isfinite(actual) && std::isfinite(expected) &&
        std::abs(actual - expected) <= absoluteTolerance + relativeTolerance * std::abs(expected);
}

void checkKernelContracts()
{
    const Panel3 panel(Node{0.0, 0.0, 0.0}, Node{1.0, 0.0, 0.0}, Node{0.0, 1.0, 0.0});
    const Panel3 separated(Node{2.0, 0.0, 0.0}, Node{3.0, 0.0, 0.0}, Node{2.0, 1.0, 0.0});
    const Panel3 degenerate(Node{0.0, 0.0, 0.0}, Node{1.0, 0.0, 0.0}, Node{1.0, 1e-14, 0.0});
    require(degenerate.isNullTriangle(), "Near-degenerate triangle was not rejected by flow5");

    Panel3::setQuadratureOrder(5);
    Panel3::setRFF(10);
    for (bool nf : {false, true}) {
        Panel3::setNintcheuFataMethod(nf);
        std::array<double, 9> block;
        panel.scalarProductDoubletPotential(panel, true, block.data());
        // Integrals of products of linear barycentric basis functions are
        // area/6 on the diagonal and area/12 off the diagonal.
        for (int k = 0; k < 3; ++k)
            for (int l = 0; l < 3; ++l)
                require(close(block[3*k+l], 2 * std::numbers::pi * panel.area() / (k == l ? 6 : 12)),
                        "Self block differs from the analytical barycentric mass matrix");

        separated.scalarProductDoubletPotential(panel, false, block.data());
        require(std::all_of(block.begin(), block.end(), [](double value) { return value == 0; }),
                "Disjoint coplanar doublet block should vanish");

        const auto center = panel.CoG();
        std::array<double, 3> positive, negative, suppressed;
        panel.doubletBasisPotential(center + Vector3d{0, 0, 0.5 * INPLANEPRECISION},
                                    false, suppressed.data(), true);
        panel.doubletBasisPotential(center + Vector3d{0, 0, 2 * INPLANEPRECISION},
                                    false, positive.data(), true);
        panel.doubletBasisPotential(center - Vector3d{0, 0, 2 * INPLANEPRECISION},
                                    false, negative.data(), true);
        for (int i = 0; i < 3; ++i) {
            require(suppressed[i] == 0, "Point below in-plane tolerance should vanish");
            require(std::isfinite(positive[i]) && positive[i] < 0 && close(positive[i], -negative[i]),
                    "Near-plane doublet is not finite and antisymmetric");
        }

        const double boundary = 10 * std::sqrt(2.0);
        const double far = boundary * (1 + 1e-6);
        const double near = boundary * (1 - 1e-6);
        panel.doubletBasisPotential(center + Vector3d{0, 0, far}, false, positive.data(), true);
        panel.doubletBasisPotential(center + Vector3d{0, 0, near}, false, negative.data(), true);
        for (int i = 0; i < 3; ++i)
            require(close(positive[i], -panel.area() / (3 * far * far)) && std::isfinite(negative[i]),
                    "Doublet far-field boundary differs from the expected approximation");
        require(!close(negative[0], -panel.area() / (3 * near * near)),
                "Doublet used the far-field approximation below the threshold");

        double source = 0;
        panel.sourceN4023Potential(center + Vector3d{0, 0, far}, false, source, 0);
        require(close(source, -panel.area() / far), "Source far-field limit differs");
        panel.sourceN4023Potential(center + Vector3d{0, 0, near}, false, source, 0);
        require(std::isfinite(source) && !close(source, -panel.area() / near),
                "Source used the far-field approximation below the threshold");
    }
}

double number(const QJsonValue &value)
{
    const auto parsed = value.toDouble(NAN);
    require(std::isfinite(parsed), "Kernel capture contains a missing or nonfinite number");
    return parsed;
}

Panel3 readPanel(const QJsonArray &vertices)
{
    require(vertices.size() == 3, "Expected three ordered triangle vertices");
    std::array<Node, 3> nodes;
    for (int i = 0; i < 3; ++i) {
        const auto coords = vertices[i].toArray();
        require(coords.size() == 3, "Expected three coordinates");
        nodes[i] = Node(number(coords[0]), number(coords[1]), number(coords[2]));
    }
    Panel3 panel(nodes[0], nodes[1], nodes[2]);
    require(!panel.isNullTriangle() && std::isfinite(panel.area()) && panel.area() > 0,
            "Unsupported degenerate kernel input");
    return panel;
}

struct Pair {
    int row;
    int column;
    bool self;
};

using Panels = std::vector<std::optional<Panel3>>;
using Kernel = void (Panel3::*)(const Panel3 &, bool, double *) const;
constexpr auto doublet = &Panel3::scalarProductDoubletPotential;
constexpr auto source = &Panel3::scalarProductSourcePotential;

template<std::size_t Width, Kernel evaluate>
double checkPair(const Pair &pair, const Panels &panels, const QJsonArray &expected)
{
    require(expected.size() == Width, "Unexpected kernel output shape");
    std::array<double, Width> actual;
    (panels[pair.row].value().*evaluate)(panels[pair.column].value(), pair.self, actual.data());
    double maxError = 0;
    for (std::size_t i = 0; i < Width; ++i) {
        const double reference = number(expected[static_cast<int>(i)]);
        require(close(actual[i], reference), "Captured and replayed kernel outputs differ");
        maxError = std::max(maxError, std::abs(actual[i] - reference));
    }
    return maxError;
}

// A standalone contraction of the actual 5th-order, 7-point quadrature
// data. Point transforms and potential evaluations are setup, outside timing.
struct QuadratureProduct {
    std::array<std::array<double, 3>, 7> weights;
    std::array<std::array<double, 3>, 7> potentials;
};

QuadratureProduct prepareProduct(const Pair &pair, const Panels &panels,
                                 const QJsonArray &branches, const GQTriangle &rule)
{
    QuadratureProduct product;
    require(branches.size() == product.weights.size() &&
            rule.weights().size() == product.weights.size(), "Unexpected quadrature size");
    const auto &receiver = panels[pair.row].value();
    const auto &emitter = panels[pair.column].value();
    for (std::size_t q = 0; q < product.weights.size(); ++q) {
        const auto coordinates = branches[static_cast<int>(q)].toObject()["point"].toArray();
        require(coordinates.size() == 3, "Missing captured quadrature point");
        const Vector3d point(number(coordinates[0]), number(coordinates[1]), number(coordinates[2]));
        const auto local = receiver.globalToLocalPosition(point);
        for (int k = 0; k < 3; ++k)
            product.weights[q][k] = receiver.area() * rule.weights()[q] * receiver.basis(local.x, local.y, k);
        emitter.doubletBasisPotential(point, pair.self, product.potentials[q].data(), true);
    }
    return product;
}

std::array<double, 9> contract(const QuadratureProduct &product)
{
    std::array<double, 9> block{};
    for (std::size_t q = 0; q < product.weights.size(); ++q)
        for (int k = 0; k < 3; ++k)
            for (int l = 0; l < 3; ++l)
                block[3*k+l] += product.weights[q][k] * product.potentials[q][l];
    return block;
}

template<class Evaluate>
void timeCases(benchmark::State &state, std::size_t cases, Evaluate evaluate)
{
    const auto batch = state.range(0);
    std::size_t next = 0;
    for (auto _ : state) {
        for (std::int64_t k = 0; k < batch; ++k) {
            auto values = evaluate(next);
            benchmark::DoNotOptimize(values);
            if (++next == cases) next = 0;
        }
    }
    state.SetItemsProcessed(state.iterations() * batch);
}

template<std::size_t Width, Kernel evaluate>
void timePairs(benchmark::State &state, const Panels &panels, const std::vector<Pair> &pairs)
{
    timeCases(state, pairs.size(), [&](std::size_t i) {
        const auto &pair = pairs[i];
        std::array<double, Width> values;
        (panels[pair.row].value().*evaluate)(panels[pair.column].value(), pair.self, values.data());
        return values;
    });
}

struct EmitterRow {
    int receiver;
    int self = -1;
    std::vector<Panel3> emitters;
};

double checkBatchedRows(const Panels &panels, const std::vector<EmitterRow> &rows)
{
    double maxError = 0;
    for (const auto &row : rows) {
        const auto &receiver = panels[row.receiver].value();
        std::vector<Panel3::DoubletBlock> blocks(row.emitters.size());
        receiver.doubletPotentialBatch(row.emitters, row.self, blocks);
        for (std::size_t j = 0; j < row.emitters.size(); ++j) {
            Panel3::DoubletBlock reference;
            receiver.scalarProductDoubletPotential(row.emitters[j], int(j) == row.self, reference.data());
            for (std::size_t k = 0; k < reference.size(); ++k) {
                require(close(blocks[j][k], reference[k]), "CPU-batched block differs from the reference");
                maxError = std::max(maxError, std::abs(blocks[j][k] - reference[k]));
            }
        }
    }
    return maxError;
}

void timeRows(benchmark::State &state, const Panels &panels,
              const std::vector<EmitterRow> &rows, bool batched)
{
    const auto largest = std::max_element(rows.begin(), rows.end(), [](const auto &a, const auto &b) {
        return a.emitters.size() < b.emitters.size();
    });
    std::vector<Panel3::DoubletBlock> blocks(largest->emitters.size());
    std::size_t next = 0;
    std::int64_t pairs = 0;
    for (auto _ : state) {
        const auto &row = rows[next];
        const auto &receiver = panels[row.receiver].value();
        const auto size = row.emitters.size();
        if (batched)
            receiver.doubletPotentialBatch(row.emitters, row.self, std::span(blocks).first(size));
        else
            for (std::size_t j = 0; j < size; ++j)
                receiver.scalarProductDoubletPotential(row.emitters[j], int(j) == row.self, blocks[j].data());
        benchmark::DoNotOptimize(blocks.data());
        benchmark::ClobberMemory();
        pairs += size;
        if (++next == rows.size()) next = 0;
    }
    state.SetItemsProcessed(pairs);
}


} // namespace

int main(int argc, char **argv)
{
    try {
        require(argc >= 2, "Usage: kernel-bench KERNEL_PAIRS.json [Google Benchmark flags]");
        checkKernelContracts();
        QFile file(QString::fromLocal8Bit(argv[1]));
        require(file.open(QIODevice::ReadOnly), "Could not read kernel capture");
        const auto capture = QJsonDocument::fromJson(file.readAll()).object();
        require(capture["schema_version"].toInt() == 1, "Unsupported kernel reference schema");
        const auto settings = capture["numerical_settings"].toObject();
        require(settings["precision"].toString() == "double" &&
                settings["quadrature_order"].toInt() == 5,
                "Kernel replay expects FP64 with quadrature order 5");
        Panel3::setQuadratureOrder(5);
        Panel3::setRFF(number(settings["far_field_panel_lengths"]));
        const auto integral = settings["integral_method"].toString();
        require(integral == "nintcheu-fata" || integral == "alternate", "Unexpected integral method");
        Panel3::setNintcheuFataMethod(integral == "nintcheu-fata");

        const int panelCount = capture["panel_count"].toInt(-1);
        require(panelCount > 0 && panelCount <= 5120, "Invalid captured panel count");
        Panels panels(panelCount);
        std::vector<Pair> doublets, sources;
        std::vector<QuadratureProduct> products;
        const GQTriangle rule(5);
        double doubletError = 0, sourceError = 0, productError = 0;
        for (const auto &item : capture["samples"].toArray()) {
            const auto sample = item.toObject();
            const Pair pair{sample["row"].toInt(-1), sample["column"].toInt(-1), sample["self"].toBool()};
            require(pair.row >= 0 && pair.row < panelCount && pair.column >= 0 && pair.column < panelCount &&
                    pair.self == (pair.row == pair.column), "Invalid panel-pair indices");
            if (!panels[pair.row]) panels[pair.row] = readPanel(sample["receiver"].toArray());
            if (!panels[pair.column]) panels[pair.column] = readPanel(sample["emitter"].toArray());
            const auto expected = sample["values"].toArray();
            if (sample["name"].toString() == "doublet_potential") {
                doubletError = std::max(doubletError, checkPair<9, doublet>(pair, panels, expected));
                doublets.push_back(pair);
                const auto product = prepareProduct(pair, panels, sample["branches"].toArray(), rule);
                const auto block = contract(product);
                for (std::size_t i = 0; i < block.size(); ++i) {
                    const double reference = number(expected[static_cast<int>(i)]);
                    require(close(block[i], reference), "Outer quadrature disagrees with the production block");
                    productError = std::max(productError, std::abs(block[i] - reference));
                }
                products.push_back(product);
            } else {
                require(sample["name"].toString() == "source_potential", "Unexpected kernel name");
                sourceError = std::max(sourceError, checkPair<3, source>(pair, panels, expected));
                sources.push_back(pair);
            }
        }
        require(!doublets.empty() && !sources.empty(), "Expected both source and doublet samples");
        std::vector<EmitterRow> rows;
        for (const auto &pair : doublets) {
            if (rows.empty() || rows.back().receiver != pair.row)
                rows.push_back(EmitterRow{pair.row, -1, {}});
            auto &row = rows.back();
            if (pair.self) row.self = static_cast<int>(row.emitters.size());
            row.emitters.push_back(panels[pair.column].value());
        }
        const double batchedError = checkBatchedRows(panels, rows);
        std::cerr << "Verified " << doublets.size() << " doublet and " << sources.size()
                  << " source interactions. Maximum absolute differences: " << doubletError
                  << " and " << sourceError << "; outer quadrature " << productError << "; CPU-batched " << batchedError << '\n';

        // Remove the input filename before handing options to Google Benchmark.
        std::move(argv + 2, argv + argc + 1, argv + 1);
        --argc;
        benchmark::Initialize(&argc, argv);
        if (benchmark::ReportUnrecognizedArguments(argc, argv)) return 1;
        benchmark::RegisterBenchmark("doublet_potential", [&](benchmark::State &state) {
            timePairs<9, doublet>(state, panels, doublets);
        })->Arg(1)->Arg(64)->Unit(benchmark::kNanosecond);
        benchmark::RegisterBenchmark("source_potential", [&](benchmark::State &state) {
            timePairs<3, source>(state, panels, sources);
        })->Arg(1)->Arg(64)->Unit(benchmark::kNanosecond);
        benchmark::RegisterBenchmark("outer_quadrature", [&](benchmark::State &state) {
            timeCases(state, products.size(), [&](std::size_t i) { return contract(products[i]); });
        })->Arg(1)->Arg(64)->Unit(benchmark::kNanosecond);
        benchmark::RegisterBenchmark("doublet_row_reference", [&](benchmark::State &state) {
            timeRows(state, panels, rows, false);
        })->Unit(benchmark::kNanosecond);
        benchmark::RegisterBenchmark("doublet_row_batched", [&](benchmark::State &state) {
            timeRows(state, panels, rows, true);
        })->Unit(benchmark::kNanosecond);
        benchmark::RunSpecifiedBenchmarks();
        benchmark::Shutdown();
        return 0;
    } catch (const std::exception &error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
