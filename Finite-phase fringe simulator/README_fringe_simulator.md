# Finite-Phase Fringe Simulator

## Run

Install Python packages if necessary:

    python -m pip install numpy scipy matplotlib

Run `fringe_simulator_gui.py` or double-click `launch_fringe_simulator.bat` on Windows. Python must include tkinter.

## Parameters

- Model: `P = offset + contrast/2 * sin(phase) + noise`. All probabilities, contrast, offset and noise SD use 0–1 units. Contrast is peak-to-peak. Phase zero is at mid-fringe, with positive slope.
- **Uniform: [-pi, pi] (full period):** generates phase uniformly over the complete 2π interval. The fit also uses a fixed full-period uniform phase distribution. Its phase centre is not identifiable from the probability distribution.
- **Uniform: custom interval:** enter the interval centre and **full interval length** in radians. For example, centre 0 and width 3.14159265 generate phases in [-π/2, π/2]. The fit estimates the phase centre and interval width along with the other parameters.
- Gaussian noise is independent Gaussian noise per shot. Uniform white noise is independent uniform noise per shot, with bounds ±sqrt(3) times the entered standard deviation. Both have the entered standard deviation. White refers to the absence of correlations; it does not uniquely define a probability distribution.
- The noiseless fringe must stay inside [0, 1]. Noise is additive and observations are not clipped.

## Interpretation

The program fits a likelihood that integrates over the selected uniform phase distribution. The fitter sees output probabilities only. It estimates contrast, offset and noise standard deviation using multiple-start maximum likelihood. In the custom-interval case, phase centre and interval width are also estimated. The true phase coordinates displayed in the upper plot are only available in simulation and are not inputs to the fit. For custom intervals, sine symmetry means that the phase centre is reported on the [π/2, 3π/2] branch; its physical sign is not identifiable. Short phase coverage or high noise can make several parameters poorly constrained.

This is a model-matched simulation, not a validation of the experimental noise or phase model. Converged optimizers do not guarantee a unique solution or accurate recovery. Gaussian-noise quadrature uses 256 phase points and compares the fitted log likelihood with 512; a warning appears when the difference exceeds 0.1. Uniform-noise density is calculated from phase interval probabilities. There are no Bayesian posterior samples or credible intervals, unlike the thesis Bayesian analysis.

Click **Export results...** to choose a folder for the synthetic shots CSV, fit parameters JSON and PNG. Export overwrites files of the same names within the selected folder. Settings and a seed are included for reproducibility.

## Fit comparison and uncertainty

The top table compares the input and maximum-likelihood fitted values. Relative error is `abs(fit - input) / abs(input) * 100%`. It is N/A for zero inputs, the physically ambiguous phase centre, and parameters fixed in the full-period model.

The Bootstrap SD column is a **parametric bootstrap standard deviation**, not a Bayesian credible interval. The program repeatedly generates new datasets from the fitted model and refits each dataset. Set the number of bootstrap replicates on the left (10–200; default 20). More replicates produce a more stable SD estimate but take longer; 20 is mainly useful for exploratory work. Only successful optimizer results are used, the count is displayed, and fewer than 10 successful refits are reported as N/A. Each bootstrap refit uses two starting points and may miss alternative optima. For a custom phase interval, the centre is mapped onto the equivalent sine branch closest to the original fit; its SD can still be unreliable near symmetry boundaries or with multimodal fits. Bootstrap estimates are conditional on the assumed fitted model and do not include systematic, model-selection, or experimental calibration uncertainty.

The displayed empirical CDF distance D compares the sample and the fitted probability distribution. Smaller D means closer agreement in this descriptive sense. It has no associated goodness-of-fit p-value and a small D does not establish that the generating model or all individual parameters are correct. Exports include a CSV of successful bootstrap fits.
