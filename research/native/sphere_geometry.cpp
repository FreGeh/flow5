#include "sphere_geometry.h"

#include <cmath>
#include <cstddef>
#include <numbers>
#include <stdexcept>
#include <unordered_map>
#include <utility>

#include <QCryptographicHash>
#include <gmsh.h>
#include <fusestl.h>
#include <geom_global.h>
#include <objects3d.h>

namespace flow5_research {

int icosahedral_splits(int target_triangles)
{
    if (target_triangles < 20 || target_triangles % 20 != 0)
        throw std::runtime_error("Icosahedral sphere requires 20 * 4^k triangles");
    int ratio = target_triangles / 20;
    int splits = 0;
    while (ratio > 1) {
        if (ratio % 4 != 0)
            throw std::runtime_error("Icosahedral sphere requires 20 * 4^k triangles");
        ratio /= 4;
        ++splits;
    }
    return splits;
}

std::vector<Triangle3d> build_gmsh_sphere(
    double radius,
    const Vector3d &center,
    int target_triangles)
{
    // Target triangle area ~ 4*pi*R^2 / N; equilateral edge h = sqrt(4*area / sqrt(3)).
    const double area = 4.0 * std::numbers::pi * radius * radius / static_cast<double>(target_triangles);
    const double h = std::sqrt(4.0 * area / std::sqrt(3.0));

    gmsh::clear();
    gmsh::model::add("generated_sphere");
    gmsh::model::occ::addSphere(center.x, center.y, center.z, radius);
    gmsh::model::occ::synchronize();

    gmsh::option::setNumber("Mesh.MeshSizeMin", h);
    gmsh::option::setNumber("Mesh.MeshSizeMax", h);
    gmsh::option::setNumber("Mesh.MeshSizeFromCurvature", 0);
    gmsh::option::setNumber("Mesh.Algorithm", 1); // MeshAdapt, matching flow5's gmesh::tessellateBRep
    gmsh::option::setNumber("General.NumThreads", 1);
    gmsh::model::mesh::generate(2);

    std::vector<std::size_t> node_tags;
    std::vector<double> coords;
    std::vector<double> param_coords;
    gmsh::model::mesh::getNodes(node_tags, coords, param_coords);

    std::unordered_map<std::size_t, Vector3d> vertices;
    vertices.reserve(node_tags.size());
    for (std::size_t i = 0; i < node_tags.size(); ++i) {
        vertices.emplace(
            node_tags[i],
            Vector3d(coords[3 * i], coords[3 * i + 1], coords[3 * i + 2])
        );
    }

    std::vector<std::size_t> element_tags;
    std::vector<std::size_t> element_nodes;
    gmsh::model::mesh::getElementsByType(2, element_tags, element_nodes);
    if (element_tags.empty() || element_nodes.size() != 3 * element_tags.size())
        throw std::runtime_error("Gmsh failed to generate triangular surface elements");

    std::vector<Triangle3d> triangles;
    triangles.reserve(element_tags.size());
    for (std::size_t i = 0; i < element_tags.size(); ++i) {
        Vector3d p0 = vertices.at(element_nodes[3 * i]);
        Vector3d p1 = vertices.at(element_nodes[3 * i + 1]);
        Vector3d p2 = vertices.at(element_nodes[3 * i + 2]);
        const Vector3d centroid = (p0 + p1 + p2) / 3.0;
        if (((p1 - p0) * (p2 - p0)).dot(centroid - center) < 0.0)
            std::swap(p1, p2);

        auto make_node = [&](const Vector3d &pt) {
            Node node;
            node.set(pt.x, pt.y, pt.z);
            Vector3d radial = pt - center;
            radial.normalize();
            node.setNormal(radial);
            return node;
        };
        triangles.emplace_back(make_node(p0), make_node(p1), make_node(p2));
    }
    return triangles;
}

std::vector<Triangle3d> build_icosahedral_sphere(
    double radius,
    const Vector3d &center,
    int target_triangles)
{
    const int splits = icosahedral_splits(target_triangles);
    std::vector<Triangle3d> triangles;
    geom::makeSphere(radius, splits, triangles);
    if (center.x != 0.0 || center.y != 0.0 || center.z != 0.0) {
        for (auto &tri : triangles)
            tri.translate(center);
    }
    return triangles;
}

PlaneXfl *build_generated_sphere_plane(
    const std::string &mesh_policy,
    double radius,
    const Vector3d &center,
    int target_triangles)
{
    std::vector<Triangle3d> triangles;
    if (mesh_policy == "gmsh")
        triangles = build_gmsh_sphere(radius, center, target_triangles);
    else
        triangles = build_icosahedral_sphere(radius, center, target_triangles);

    auto *fuse = new FuseStl;
    fuse->setName("Generated sphere");
    fuse->setTriangles(triangles);
    std::string mesh_log;
    fuse->makeDefaultTriMesh(mesh_log, "");

    auto *plane = new PlaneXfl;
    plane->setName("Generated sphere");
    Objects3d::insertPlane(plane);
    plane->addFuse(fuse);
    return plane;
}

std::string compute_trimesh_hash(const TriMesh &mesh)
{
    QCryptographicHash hasher(QCryptographicHash::Sha256);
    for (const auto &panel : mesh.panels()) {
        for (int iv = 0; iv < 3; ++iv) {
            const Node &v = panel.vertexAt(iv);
            const double coords[3] = {v.x, v.y, v.z};
            hasher.addData(QByteArrayView(reinterpret_cast<const char *>(coords), sizeof(coords)));
        }
    }
    return hasher.result().toHex().toStdString();
}

} // namespace flow5_research
