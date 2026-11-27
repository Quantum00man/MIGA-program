# Long-baseline Bragg figures

**Scientific interpretation under review:** `02_atomic_transfer.pdf`, `04_sensitivity_function.pdf` and their discussion in `long_baseline_analysis.tex`/`.pdf` show the normalized total-output response for a specific assumed pulse-phase operating point. The 3 km results have not been established as the sensitivity of the symmetric Mach–Zehnder main-path phase in the experiment. The independent `algorithm_audit_3km.py` compares that output-probability model with an explicitly selected main-path pair; run `python algorithm_audit_3km.py`. The audit is a two-level calculation, not a complete multi-momentum wave-packet simulation. The original figures and LaTeX have not yet been replaced by main-path results.

The four PDF figures are the latest versions. The sequence diagram compresses the free-evolution intervals; the actual pulse-center separation is T = 250 ms. Pulse widths are 30–60–30 µs (Gaussian values are intensity FWHM). The atom–reflector distances are 150, 1,000, and 3,000 m.

The transfer figure shows dimensionless atomic local-phase response |H_AI|². In the upper row, the original propagation model is sampled more densely and adaptively refined around each low-frequency minimum; the lower row displays a 4 Hz local mean of |H_AI|². The common vertical range starts at 10⁻¹⁰: values below that edge are outside the displayed range, and values below it in the lower row are omitted. No minimum is forced to have a particular value. This is not the full laser frequency-noise-to-atom-phase transfer, and does not include a gravitational-wave propagation model.

The figures use fixed-input Model B, resonant two-level dynamics, and Bragg order n = 1. The square and Gaussian pulse intensities are individually calibrated to ideal pulse areas at zero distance, then held fixed as distance changes.

The data subfolder contains the underlying sampled transfer values, effective pulse area versus distance, and the pulse-area and fringe-slope values for the six displayed cases. The pulse sequence figure plots normalized input intensity, its delayed reflected copy, and the square root of their product.

The sensitivity-function figure displays the full three-pulse sequence for each distance and a close-up of the middle pulse at 3 km. Its values are normalized by the output probability's local fringe slope, separately for each case; the `sensitivity_function_data.csv` file includes both the full-sequence and close-up samples.

## Python files

- `organized_figures.py` creates the sequence and transfer figures using the saved transfer data and recalculates the refined low-frequency samples; run `python organized_figures.py` from this folder.
- `make_figures.py` contains the shared parameters, plotting settings, export helpers and pulse-area calculation. Running it recreates the pulse-area figure and earlier diagnostic figures.
- `revised_figures.py` recreates the sampled atomic transfer data and earlier diagnostic figures.
- `sensitivity_figures.py` recreates the sensitivity-function PDF and its data; run `python sensitivity_figures.py` from this folder.
- `algorithm_audit_3km.py` independently checks the selected two-path sensitivity formulas, their symmetry, their ideal-pulse limit, and their differences from the existing total-output calculation. It reads existing files and does not overwrite the figures.
- `bragg_transfer_function_propagation_ui.py` is the underlying calculation model. `audit_panel_alignment.py` supports the layout check.

Python with NumPy and Matplotlib is required. Run `python organized_figures.py` to reproduce the sequence and transfer PDFs; to recreate the pulse-area PDF, run `python -c "import make_figures; make_figures.area()"`. To recompute the high-frequency transfer data first, run `python -c "import revised_figures; revised_figures.squared_transfer(export_plots=False)"`.
