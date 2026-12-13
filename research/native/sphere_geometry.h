#ifndef FLOW5_RESEARCH_SPHERE_GEOMETRY_H
#define FLOW5_RESEARCH_SPHERE_GEOMETRY_H

#include <string>
#include <vector>

#include <planexfl.h>
#include <triangle3d.h>
#include <trimesh.h>
#include <vector3d.h>

namespace flow5_research {

int icosahedral_splits(int target_triangles);

std::vector<Triangle3d> build_gmsh_sphere(
    double radius,
    const Vector3d &center,
    int target_triangles);

std::vector<Triangle3d> build_icosahedral_sphere(
    double radius,
    const Vector3d &center,
    int target_triangles);

PlaneXfl *build_generated_sphere_plane(
    const std::string &mesh_policy,
    double radius,
    const Vector3d &center,
    int target_triangles);

std::string compute_trimesh_hash(const TriMesh &mesh);

} // namespace flow5_research

#endif
