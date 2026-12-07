#pragma once

class TriMesh;
class PlanePolar;
class Vector3d;

void runContinuousGalerkin(const TriMesh &mesh, const PlanePolar &polar,
                           const Vector3d &wind, int doubletDegree, int sourceDegree);
void verifyContinuousGalerkin();
