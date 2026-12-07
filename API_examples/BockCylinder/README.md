# Bock cylinder benchmark

This standalone flow5 example takes the 32-sided circle at zero incidence from Bock's Fig. 1a and extrudes it into a closed cylinder. The radius is 1 m, the length is 24 m along z, and the uniform inflow is 1 m/s along +x. The nonlifting geometry needs no trailing edge, wake, or Kutta condition. Comparing the middle ring with the analytical circle solution gives a physical check independent of the linear solve. [Bock (2021), §§2.1–3.1](https://doi.org/10.1007/978-3-030-79561-0_55)

## Continuous Galerkin formulation

The default mode, `p21`, uses continuous quadratic doublets and continuous linear sources. The perturbation satisfies the 3D Laplace equation. The Morino condition sets its interior trace to zero. The same doublet basis tests that trace on every triangle.

| Mode | Doublet basis | Source basis | Doublet DOFs on the default mesh |
|---|---|---|---:|
| `p21` (default) | Continuous quadratic | Continuous linear | 1,666 |
| `p20` | Continuous quadratic | Constant per triangle | 1,666 |
| `p11` | Continuous linear | Continuous linear | 418 |
| `p10` | Continuous linear | Constant per triangle | 418 |
| `baseline` | Independent linear basis on each triangle | Constant per triangle | 2,496 |

For barycentric coordinates $\lambda_i$, the linear basis is $\lambda_i$. The quadratic vertex functions are $\lambda_i(2\lambda_i-1)$ and the edge functions are $4\lambda_i\lambda_{i+1}$ with cyclic indices. The doublet map $A_\mu$ identifies vertex DOFs by mesh node index and edge DOFs by the sorted pair of endpoint indices. The linear source map $A_\sigma$ uses vertex indices. Constant sources use one index per panel.

For linear sources, project the prescribed panel strength $g=-\mathbf U_\infty\cdot\mathbf n/(4\pi)$ into the continuous P1 space. Assemble the exact P1 mass matrix and solve

$$
\sum_b\left(\int_S\psi_a\psi_b\,dS\right)\sigma_b
=\int_S\psi_a g\,dS .
$$

The projection is a choice for piecewise-flat 3D geometry, where the normal changes at edges. Bock specifies continuous sources and prescribed normal inflow without giving a projection rule for this geometry.

Each triangle pair contributes a local doublet block and source block. In `p21` these are $6\times6$ and $6\times3$. The example scatters the blocks directly into the dense global matrices using the index maps, which implement the Boolean products below.

$$
\mu_{\mathrm{loc}}=A_\mu\mu,\qquad
C=A_\mu^T C_{\mathrm{loc}} A_\mu,\qquad
B=A_\mu^T B_{\mathrm{loc}} A_\sigma,\qquad
C\mu=-B\sigma .
$$

The inner integrals use flow5's unnormalized kernels. The source kernel is $-1/R$ and the doublet kernel is $-z/R^3$, where $z$ is the signed field-point distance above the source plane. Linear source moments use the NASA 4023 constant integral and an analytical edge primitive. Quadratic doublets contract the Nintcheu Fata moments through degree two. For off-plane points projected onto an edge or vertex, an exact solid angle and analytical edge moments avoid shifting the evaluation point. Coplanar off-diagonal doublet terms vanish. As in the existing flow5 kernel, normal distances below the library’s `INPLANEPRECISION` (currently 1e-6 m) are treated as coplanar. On the self triangle, the interior doublet trace is $+2\pi$ times the basis value. The weakly singular source trace is integrated analytically. The outer integral uses a degree-eight Gaussian triangle rule, and the far-field approximation is disabled. The global solve reuses flow5's pivoted LAPACK LU.

Gather the local doublets and differentiate the polynomial at the desired barycentric position. With outward normal $\mathbf n$ the native flow5 convention gives

$$
\mathbf u_t
=\mathbf U_\infty-(\mathbf U_\infty\cdot\mathbf n)\mathbf n
 -4\pi\sum_a\mu_a\nabla_S N_a,\qquad
C_p=1-\frac{|\mathbf u_t|^2}{|\mathbf U_\infty|^2}.
$$

The potential is continuous across panel edges. Its gradient is evaluated from each panel's own trace and can differ across an edge. The midspan check uses both traces, integrated with equal weights. The main differences from Bock are the finite 3D cylinder, the 3D kernel and triangular elements, and the chosen source projection. The fixed outer rule approximates the Galerkin integrals, including near adjacent panels.

## Build and run

From the flow5 repository root, with the updated flow5 headers and shared libraries built from this checkout, run

```sh
cmake -S API_examples/BockCylinder -B API_examples/BockCylinder/build/example -DCMAKE_BUILD_TYPE=Release
cmake --build API_examples/BockCylinder/build/example
OPENBLAS_NUM_THREADS=1 API_examples/BockCylinder/build/example/BockCylinder
```

For a source build on Ubuntu, the commands below use the repository's qmake projects and build only the two required flow5 libraries. They require qmake6, a C++20 compiler with `std::format`, and the OpenCASCADE 7.9, Gmsh, OpenBLAS and LAPACK development files. The two forwarding headers and qmake link override accommodate Ubuntu's OpenBLAS header layout and library name. Run these commands from the repository root.

```sh
src="$PWD"
b="$src/API_examples/BockCylinder/build"
mkdir -p "$b/XFoil-lib" "$b/flow5-lib" "$b/include/openblas"
printf '#include <lapack.h>\n' > "$b/include/openblas/lapack.h"
printf '#include <cblas.h>\n' > "$b/include/openblas/cblas.h"

(cd "$b/XFoil-lib" && qmake6 "$src/XFoil-lib/XFoil-lib.pro" && make -j4)
(cd "$b/flow5-lib" && qmake6 "$src/flow5-lib/flow5-lib.pro" -after \
    "INCLUDEPATH+=$b/include" 'LIBS-=-lopenblasp' 'LIBS+=-lopenblas' \
    "QMAKE_RPATHDIR+=$b/XFoil-lib" && make -j4)

cmake -S API_examples/BockCylinder -B "$b/example" -DCMAKE_BUILD_TYPE=Release \
    -DFLOW5_LIBRARY="$b/flow5-lib/libflow5-lib.so"
cmake --build "$b/example"
OPENBLAS_NUM_THREADS=1 "$b/example/BockCylinder"
```

## Verification

Run the executable with `--check` for basis interpolation and partition of unity, edge continuity, local-to-global accumulation, analytical kernel comparisons against independent quadrature, the interior jump, the weakly singular source integral and direct polynomial gradients. Each continuous run checks the linear residual and reports midspan pressure error against the analytical infinite-cylinder curve as a physical sanity check. Both metrics use the default 32-sector geometry unless a sector count and cylinder length are given after the mode.

The discontinuous `baseline` mode retains its original timings, nodal pressure check and speed-error sweep. The existing [comparison plot](speed-convergence.png) shows that baseline. [METHOD.md](METHOD.md) describes the baseline mathematics and its comparison to DLR.
