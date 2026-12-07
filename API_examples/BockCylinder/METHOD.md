# Discontinuous Galerkin cylinder baseline

This note and its plot describe the original `baseline` mode. See the [README](README.md) for the continuous quadratic default.

## 1. Geometry and flow

Bock’s 32-sided circle is extruded into a closed cylinder of radius 1 m and length 24 m. The surface is divided into 832 flat triangles. Uniform flow at 1 m/s crosses the cylinder perpendicular to its axis. The steady, incompressible, irrotational flow satisfies

$$
\nabla^2\Phi=0,\qquad
\Phi=\mathbf U_\infty\cdot\mathbf x+\phi .
$$

## 2. Boundary condition and panel strengths

The Morino condition sets the perturbation potential $\phi$ to zero on the interior side of the surface. Each triangle has a constant source strength prescribed by the normal freestream and three unknown linear doublet coefficients. In the physical sign convention used here to describe the method,

$$
\sigma_j=\mathbf U_\infty\cdot\mathbf n_j,\qquad
\mu|_{T_j}=\sum_{k=1}^{3}\mu_{jk}\lambda_{jk},
$$

where $\mathbf n_j$ is the outward normal and $\lambda_{jk}$ are the linear barycentric functions. Doublet coefficients are independent across triangles.

## 3. Galerkin assembly and solve

Each linear doublet basis function $\lambda_i$ also tests the interior potential on its triangle $T_i$.

$$
\int_{T_i}\lambda_i(\mathbf x)\,\phi^-(\mathbf x)\,\mathrm dS=0
\qquad\Longrightarrow\qquad
C\boldsymbol\mu=-B\boldsymbol\sigma .
$$

$C$ contains doublet influences and $B$ contains source influences. The solver integrates each influencing panel analytically and applies seven-point Gaussian quadrature on each test triangle. Pivoted LU factorization and back substitution give the doublet coefficients.

## 4. Surface pressure and verification

flow5 averages the solved doublet values at shared nodes and fits a tangential gradient from neighboring nodes. It combines the resulting perturbation velocity with the freestream and evaluates the pressure coefficient using Bernoulli’s equation.

$$
C_p=1-\frac{\lVert\mathbf u_t\rVert^2}{\lVert\mathbf U_\infty\rVert^2}.
$$

The example checks the linear residual and compares the pressure at the 32 midspan nodes with the infinite-cylinder solution. Here $\theta$ is measured from the freestream direction.

$$
C_{p,\mathrm{ref}}(\theta)=1-4\sin^2\theta .
$$

## 5. Comparison with DLR

| Aspect | DLR circle case | flow5 benchmark |
|---|---|---|
| Geometry | 2D circle with 32 straight panels | Same 32-sided cross-section extruded into a finite 3D cylinder. Midspan is the closest analogue. |
| Governing formulation | Morino internal Dirichlet condition, prescribed sources and Galerkin testing for the doublets | Same formulation with the 3D potential kernel. Both use analytical inner integration and Gaussian outer quadrature. |
| Panel basis | Continuous linear sources and continuous quadratic doublets | Constant sources and linear doublets with independent coefficients on each triangle. |
| Surface pressure | Differentiate the doublet basis locally and apply Bernoulli’s equation | Recover the gradient from neighboring nodes and apply the same Bernoulli relation. |

The benchmark reproduces DLR’s boundary-integral and Galerkin workflow at lower polynomial order. The measured midspan RMS pressure error of 0.0271 is relative to the analytical infinite-cylinder solution. It measures agreement with that physical reference. DLR’s high-order accuracy and convergence would require a separate comparison.

[Bock (2021), §§2.1–3.1](https://doi.org/10.1007/978-3-030-79561-0_55)

## 6. Surface-speed convergence

![Log–log comparison of surface-speed errors](speed-convergence.png)

At 32 circumferential panels, the 24 m cylinder gives an error of 0.0314,
close to the DLR estimate of 0.032 for the same polynomial orders. At 128
panels, the 24 m and 48 m cylinders give 0.0147 and 0.00475, respectively.
DLR’s quadratic-doublet case reaches about 0.00010 at that resolution.

At each resolution, the cylinder has 12 axial bands. The flow5 curve uses
linearly interpolated midspan nodal speeds, recovered from the pressure
coefficient. The error is integrated on the unit circle by three-point Gaussian
quadrature on each angular interval.

$$
\varepsilon_2 =
\left[\int_0^{2\pi}
\left(\frac{\lVert\mathbf u_{t,\mathrm{flow5}}(\theta)\rVert}
{\lVert\mathbf U_\infty\rVert}-2|\sin\theta|\right)^2
\,\mathrm d\theta\right]^{1/2}.
$$

The DLR markers are approximate readings of Fig. 4b. DLR integrates along its
2D panels and evaluates speed from local doublet derivatives. The flow5 curves
therefore compare the error scale and trend against the same analytical
solution, with differences in surface dimension, velocity reconstruction, and
integration path. The second cylinder length shows sensitivity to the ends
and to axial panel spacing, which changes with length at fixed band count.

The example accepts optional arguments for circumferential panel count and
cylinder length in metres. The plotted sweeps use 16, 32, 64, and 128 panels
at lengths 24 m and 48 m. Each run reports the integrated error as
`midspan_speed_l2`.
