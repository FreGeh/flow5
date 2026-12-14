#include "kernels.h"

#include <algorithm>
#include <cassert>
#include <stdexcept>

#include <researchprofile.h>

namespace flow5::kernels {
namespace {

template<unsigned Columns>
void accumulate(const SourceBlock &weights, const double *potential, double *block)
{
    for (unsigned row = 0; row < 3; ++row)
        for (unsigned column = 0; column < Columns; ++column)
            block[row * Columns + column] += weights[row] * potential[column];
}

template<class Evaluate, class Block>
void evaluatePairs(const ReceiverRow &row, std::span<Block> blocks,
                   [[maybe_unused]] const char *name, Evaluate evaluate)
{
    assert(blocks.size() == row.emitters.size());
    FL5_OBSERVE(
        const bool capture = row.samplePairs && row.self >= 0 &&
            row.emitters.size() <= 5120 && researchprofile::kernelPairs() &&
            row.self % ((row.emitters.size() + 79) / 80) == 0;
    )
    for (std::size_t j = 0; j < row.emitters.size(); ++j)
    {
        FL5_OBSERVE(
            if (capture && researchprofile::selectedPair(row.self, int(j), int(row.emitters.size())))
            {
                researchprofile::PairSample sample;
                evaluate(j);
                sample.write(name, row.self, int(j), row.receiver, row.emitters[j],
                             blocks[j].data(), blocks[j].size());
                continue;
            }
        )
        evaluate(j);
    }
}

void prepareQuadrature(const Panel3 &receiver, Workspace &work)
{
    const auto &rule = Panel3::quadratureRule();
    work.points.resize(rule.points().size());
    work.weights.resize(rule.points().size());
    for (std::size_t i = 0; i < rule.points().size(); ++i)
    {
        const auto &q = rule.points()[i];
        const auto &v = receiver.m_Sl;
        const double x = v[0].x*(1.0-q.x-q.y) + v[1].x*q.x + v[2].x*q.y;
        const double y = v[0].y*(1.0-q.x-q.y) + v[1].y*q.x + v[2].y*q.y;
        auto &point = work.points[i];
        receiver.localToGlobalPosition(x, y, 0.0, point.x, point.y, point.z);
        for (int k = 0; k < 3; ++k)
            work.weights[i][k] = receiver.basis(x, y, k) * rule.weights()[i];
    }
}

template<unsigned Columns, class Evaluate, class Block>
void contractRow(const ReceiverRow &row, std::span<Block> blocks,
                 const Contraction &contract, Workspace &work, Evaluate evaluate)
{
    prepareQuadrature(row.receiver, work);
    const auto stride = work.points.size() * Columns;
    work.potentials.resize(blocks.size() * stride);
    work.contracted.resize(blocks.size() * 3 * Columns);
    for (std::size_t j = 0; j < blocks.size(); ++j)
        for (std::size_t q = 0; q < work.points.size(); ++q)
            evaluate(j, q, work.potentials.data() + j * stride + q * Columns);
    contract({work.weights, work.potentials, work.contracted, Columns});
    for (std::size_t j = 0; j < blocks.size(); ++j)
        for (unsigned k = 0; k < 3 * Columns; ++k)
            blocks[j][k] = work.contracted[j * 3 * Columns + k] * row.receiver.area();
}

void doubletBatch(const ReceiverRow &row, std::span<DoubletBlock> blocks,
                  const Contraction &contract, Workspace &work)
{
    const auto evaluate = [&](std::size_t j, std::size_t q, double *potential) {
        row.emitters[j].doubletBasisPotential(work.points[q], int(j) == row.self, potential, true);
    };
    if (contract)
    {
        contractRow<3>(row, blocks, contract, work, evaluate);
        return;
    }
    prepareQuadrature(row.receiver, work);
    evaluatePairs(row, blocks, "doublet_potential", [&](std::size_t j) {
        auto &block = blocks[j];
        block.fill(0.0);
        for (std::size_t q = 0; q < work.points.size(); ++q)
        {
            double potential[3]{};
            evaluate(j, q, potential);
            accumulate<3>(work.weights[q], potential, block.data());
        }
        for (double &value : block) value *= row.receiver.area();
    });
}

void doubletReference(const ReceiverRow &row, std::span<DoubletBlock> blocks,
                      const Contraction &contract, Workspace &work)
{
    if (contract)
    {
        doubletBatch(row, blocks, contract, work);
        return;
    }
    evaluatePairs(row, blocks, "doublet_potential", [&](std::size_t j) {
        row.receiver.scalarProductDoubletPotential(row.emitters[j], int(j) == row.self, blocks[j].data());
    });
}

void sourceReference(const ReceiverRow &row, std::span<SourceBlock> blocks,
                     const Contraction &contract, Workspace &work)
{
    if (contract)
    {
        contractRow<1>(row, blocks, contract, work, [&](std::size_t j, std::size_t q, double *potential) {
            *potential = 0;
            if (!row.emitters[j].isMidPanel())
                row.emitters[j].sourceN4023Potential(work.points[q], int(j) == row.self, *potential, 0);
        });
        return;
    }
    evaluatePairs(row, blocks, "source_potential", [&](std::size_t j) {
        if (row.emitters[j].isMidPanel())
            blocks[j].fill(0.0);
        else
            row.receiver.scalarProductSourcePotential(row.emitters[j], int(j) == row.self, blocks[j].data());
    });
}

template<unsigned Columns>
void contractBlocks(const QuadratureBatch &batch, std::size_t emitters)
{
    for (std::size_t j = 0; j < emitters; ++j)
    {
        auto block = batch.output.subspan(j * 3 * Columns, 3 * Columns);
        std::fill(block.begin(), block.end(), 0.0);
        for (std::size_t q = 0; q < batch.weights.size(); ++q)
            accumulate<Columns>(batch.weights[q],
                                batch.potentials.data() + (j * batch.weights.size() + q) * Columns,
                                block.data());
    }
}

} // namespace

const Set &cpu()
{
    static const Set kernels{doubletReference, sourceReference, {}};
    return kernels;
}

const Doublet &cpuBatchedDoublet()
{
    static const Doublet kernel = doubletBatch;
    return kernel;
}

void contractCpu(const QuadratureBatch &batch)
{
    if (batch.columns != 1 && batch.columns != 3)
        throw std::invalid_argument("Quadrature requires one or three emitter basis functions");
    const auto blockSize = 3 * batch.columns;
    const auto emitters = batch.output.size() / blockSize;
    const auto samples = batch.potentials.size() / batch.columns;
    if (batch.output.size() % blockSize || batch.potentials.size() % batch.columns ||
        (emitters == 0 ? samples != 0 :
         samples % emitters || samples / emitters != batch.weights.size()))
        throw std::invalid_argument("Quadrature batch dimensions do not match");
    if (batch.columns == 1) contractBlocks<1>(batch, emitters);
    else contractBlocks<3>(batch, emitters);
}

} // namespace flow5::kernels
