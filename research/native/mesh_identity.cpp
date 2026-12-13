#include "mesh_identity.h"

#include <QCryptographicHash>
#include <trimesh.h>

namespace flow5_research {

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
