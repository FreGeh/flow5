#include "wing_geometry.h"

#include <algorithm>
#include <cmath>
#include <memory>
#include <stdexcept>

#include <foil.h>
#include <objects2d.h>
#include <objects3d.h>
#include <planexfl.h>

namespace flow5_research {

PlaneXfl *build_rectangular_wing(int target_triangles, double span, double chord, bool thin_surfaces, int chordwise, int spanwise)
{
    auto foil = std::make_unique<Foil>();
    if (!Objects2d::makeNacaFoil(foil.get(), 12, 200))
        throw std::runtime_error("Could not construct NACA 0012");
    foil->setName("Benchmark NACA 0012");
    const auto foil_name = foil->name();
    Objects2d::insertThisFoil(foil.get());
    foil.release();

    auto plane = std::make_unique<PlaneXfl>();
    plane->setName("Rectangular wing");
    auto *wing = plane->addWing();
    wing->setName("Rectangular wing");
    wing->makeDefaultWing();

    // Two triangles per cell, two half-spans, and twice as many spanwise cells
    // per half-span as chordwise cells. Use the same distribution at each level.
    const int nx = chordwise ? chordwise : std::max(2, static_cast<int>(std::lround(std::sqrt(target_triangles / (thin_surfaces ? 8.0 : 16.0)))));
    for (int i = 0; i < wing->nSections(); ++i) {
        auto &section = wing->section(i);
        section.setLeftFoilName(foil_name);
        section.setRightFoilName(foil_name);
        section.setChord(chord);
        section.setXOffset(0.0);
        section.setNX(nx);
        section.setNY(spanwise ? spanwise : 2 * nx);
        section.setXDistType(xfl::TANH);
        section.setYDistType(xfl::TANH);
    }
    wing->tipSection().setYPosition(span / 2.0);

    Objects3d::insertPlane(plane.get());
    return plane.release();
}

} // namespace flow5_research
