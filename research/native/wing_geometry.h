#pragma once

class PlaneXfl;

namespace flow5_research {
PlaneXfl *build_rectangular_wing(int target_triangles, double span, double chord, bool thin_surfaces, int chordwise, int spanwise);
}
