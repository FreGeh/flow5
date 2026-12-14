# Reporting framework evaluation

This evaluation followed the local investigation. It used the published 128-panel lifting wing and the recorded 80-panel sphere with a kernel-reference capture. The framework prototypes read existing run files. They did not run the solver to generate content.

## What worked in Chromium

| Candidate | Verified behavior | Cost and constraints |
|---|---|---|
| Previous P4 HTML | The committed example remains a portable fixture with the original stage tree. | Its custom style and disclosure script maintained navigation. It lacked a sortable timing grid and attached multiple implementations to the same stage. |
| Quarto 1.10.18 with Cosmo and itables 2.8.0 | Both datasets rendered offline with numeric sorting, stage search and source anchors. Pandoc MathML rendered verified Doxygen equations without loading a browser math library. | The table needed itables' packaged offline initializer. The first prototype omitted it and rendered an inactive table. The corrected document loads from disk with no network requests. Cross-stage navigation uses anchors and the table of contents. |
| Panel 1.8.10 with FastListTemplate and Tabulator | A standard cell-click callback updated the source excerpt. Switching to the sphere and filtering to matrix rows worked in the browser. | It requires a running local Python server for the linked callback. The template attempted two Open Sans requests when external network access was blocked. The table remained usable. |

Quarto is the only report renderer in the repository. It preserves the portable report contract and supports the measured workflow with a stock document layout, one standard table, and reused Matplotlib plots. Live linked selections remain a strength of the Panel prototype. The final Quarto reports were about 3.3–3.5 MiB with local browser assets embedded. The historical P4 example is roughly 331 kB. The larger HTML trades file size for a sortable and searchable table with embedded assets.

The prototype and final screenshots are in the local `research/runs/report-evaluation/screenshots/` directory. Verified at 1440 × 900 and 900 × 700 with network access blocked for the final reports. The test covered numeric sorting, stage search, source anchors, formula display, raw links after relocating the example, and the captured matrix and comparison evidence.

## Scientific checks

- The published wing records 16,384 normal-velocity pairs. Its matrix worker detail shows the actual normal-velocity operator and verified source. Specialization to the potential implementation or to the Carley branch requires matching evidence. Missing pair evidence stays unknown.
- The wing matrix-worker elapsed union is 34.335 ms and the accumulated duration is 68.503 ms. Its enclosing influence stage is 34.467 ms. The wake contribution is 66.759 ms in that run, the largest measured solver stage. Timing a separate wake kernel would require a dedicated measurement.
- The captured sphere shows the analytical Cp comparison, a sampled receiving and emitting triangle pair, the bounded matrix and the archived solve checks. Matched backend runs report the candidate backward error against the selected reference matrix and RHS.
- A single wing run reports coefficients at its recorded operating point. Symmetry and refinement evidence lives in the existing series. [P1 measurements](measurements.md#p1-shared-driver-and-wing)
- The existing Perfetto exporter and trace format remain separate. The published wing trace still loads with 50 slices and six worker links.

The reference source or sealed snapshot supplies the Doxygen excerpts. No benchmark inputs, numerical kernels, solver settings or stored measurements changed during this migration.
