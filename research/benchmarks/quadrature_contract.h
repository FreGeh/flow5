#pragma once

#include <array>
#include <cstddef>
#include <span>
#include <stdexcept>

namespace flow5_research {

// Contract preweighted receiver basis values with emitter potentials at
// matching quadrature points. The resulting block is receiver-major.
template<std::size_t Rows, std::size_t Columns>
std::array<double, Rows * Columns> contract_potentials(
    std::span<const std::array<double, Rows>> weights,
    std::span<const std::array<double, Columns>> potentials)
{
    if (weights.size() != potentials.size())
        throw std::invalid_argument("Quadrature weights and potentials must have equal point counts");

    std::array<double, Rows * Columns> block{};
    for (std::size_t q = 0; q < weights.size(); ++q)
        for (std::size_t row = 0; row < Rows; ++row)
            for (std::size_t column = 0; column < Columns; ++column)
                block[row * Columns + column] += weights[q][row] * potentials[q][column];
    return block;
}

} // namespace flow5_research
