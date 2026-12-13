#pragma once

#include <string>

class TriMesh;

namespace flow5_research {
std::string compute_trimesh_hash(const TriMesh &mesh);
}
