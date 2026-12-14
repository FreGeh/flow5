#include "kernels.h"

#include <stdexcept>

namespace flow5::kernels {

Set resolve(const Selection &selection)
{
    Set kernels = cpu();
    if (selection.doublet == "cpu-batched")
        kernels.doublet = cpuBatchedDoublet();
    else if (selection.doublet != "cpu")
        kernels.doublet = qantDoublet(selection.doublet);
    if (selection.source != "cpu")
        kernels.source = qantSource(selection.source);
    if (selection.quadrature != "cpu")
    {
        kernels.quadrature = qantContraction(selection.quadrature);
        if (!kernels.quadrature)
            throw std::invalid_argument("Unsupported quadrature kernel: " + selection.quadrature);
    }
    if (!kernels.doublet)
        throw std::invalid_argument("Unsupported doublet kernel: " + selection.doublet);
    if (!kernels.source)
        throw std::invalid_argument("Unsupported source kernel: " + selection.source);
    return kernels;
}

} // namespace flow5::kernels
