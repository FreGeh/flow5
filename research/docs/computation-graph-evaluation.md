# Computational graph viewer evaluation

Three prototypes rendered the archived 128-panel wing in Chromium. They shared the same conceptual operations and dependencies. The delivered viewer was then tested with the wing and the captured 80-panel sphere.

| Prototype | Visual inspection and interaction | Integration cost |
|---|---|---|
| Model Explorer 0.2.0 standalone | Readable graph with collapsed operation groups, selection details, search, and a timing overlay. The launch screen and full overlay statistics add controls around the graph. | Reads native graph and node-data JSON through the Python configuration API. Requires a local authenticated server. |
| Model Explorer Visualizer 0.2.0 | Same graph layout and expansion controls. The upstream option to hide the overlay statistics leaves operation detail and timing colors available. | A small HTML host uses the upstream Web Component and its local bundle. Opens directly from disk. |
| Netron 9.4.0 | Rendered the dependencies with stock controls. The first view displayed a smaller, flat graph with abbreviated operation labels. The ONNX representation holds attributes but provides no comparable namespace and timing-overlay workflow. | Requires a synthetic ONNX container with custom operators for inspection. |

The reusable Model Explorer visualizer is the selected interface. Flow5 already produces processed run artifacts, so its exporter writes the native adapter output schema directly. The standalone viewer can also open the emitted files. TT-Explorer provides the precedent for joining external measurements to graph operations and using separate performance and accuracy overlays. Its hardware execution, trace ingestion, and PCC policy serve TT-MLIR’s use case. Flow5 keeps its own residual and pressure validation and its Perfetto export. [Adapter guide](https://github.com/google-ai-edge/model-explorer/wiki/6.-Develop-Adapter-Extension) · [API guide](https://github.com/google-ai-edge/model-explorer/wiki/4.-API-Guide) · [Reusable component](https://github.com/google-ai-edge/model-explorer/tree/main/src/ui/custom_element_npm) · [TT-Explorer architecture](https://docs.tenstorrent.com/tt-mlir/tt-explorer/architecture.html) · [TT-Explorer overlays](https://docs.tenstorrent.com/tt-mlir/tt-explorer/ui.html)

TensorBoard’s graph viewer expects TensorFlow graph data. React Flow supplies primitives and layout integrations. D2 supplies diagram layout. The selected viewer provides namespace navigation, an inspector, and node-data overlays together. [TensorBoard](https://www.tensorflow.org/tensorboard/graphs) · [React Flow](https://reactflow.dev/examples) · [D2](https://d2lang.com/examples/overview/)

The graph is a curated TriLinear dataflow. It describes the numerical inputs and outputs of each operation. In particular, the unit RHS and influence assembly branches are mathematical inputs to the solve, while the recorded starts and Perfetto determine execution order. Panel-pair calculations contribute to assembly, but the worker scopes cover both evaluation and row assembly. The timing overlay therefore includes the enclosing assembly scope and leaves the individual pair operation unmeasured.

Local browser captures are in `research/runs/graph-evaluation/`. The scientific validations and their plots remain in the companion Quarto report.
