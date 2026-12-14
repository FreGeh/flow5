"""Probe the Q.ANT SDK's BF16 GEMM with a tiny flow5-style quadrature batch."""

import argparse

import numpy as np


def probe(device_id: int) -> float:
    from ml_dtypes import bfloat16
    from qant_native_computing_toolkit import generic, native

    # As in kernels.h, weights are [point, receiver basis] and potentials are
    # [emitter, point, emitter basis]. Use two emitters and three basis functions.
    weights = np.array([[0.1, 0.2, 0.3], [0.4, 0.3, 0.2], [0.5, 0.5, 0.5]])
    potentials = np.arange(18, dtype=np.float64).reshape(2, 3, 3) / 17
    expected = np.einsum("qk,jql->jkl", weights, potentials)

    # The SDK computes features @ weights.T. Give each emitter basis its own
    # feature row, then convert the result back to receiver-major blocks.
    features = np.ascontiguousarray(
        potentials.transpose(0, 2, 1).reshape(6, 3), dtype=bfloat16
    )
    filters = np.ascontiguousarray(weights.T, dtype=bfloat16)
    try:
        result = native.linear_fprop(features, filters, device_id=device_id)
    finally:
        generic.release_npu(device_id)
    blocks = np.asarray(result, dtype=np.float64).reshape(2, 3, 3).transpose(0, 2, 1)
    if not np.isfinite(blocks).all():
        raise ValueError("Q.ANT returned nonfinite coefficients")
    return float(np.max(np.abs(blocks - expected)))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device-id", type=int, default=0, help="Q.ANT SDK device ID")
    args = parser.parse_args()
    if args.device_id < 0:
        parser.error("--device-id must be nonnegative")
    try:
        error = probe(args.device_id)
    except ImportError as exc:
        parser.exit(1, f"Q.ANT probe requires the Python SDK and ml_dtypes: {exc}\n")
    except (OSError, RuntimeError, ValueError) as exc:
        parser.exit(1, f"Q.ANT probe failed: {exc}\n")
    print(f"Q.ANT BF16 quadrature, max absolute error versus FP64: {error:.6g}")


if __name__ == "__main__":
    main()
