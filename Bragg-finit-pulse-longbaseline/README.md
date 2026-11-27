# Bragg finite-pulse long-baseline gradiometer

An English-language desktop application for laser-frequency-modulation response in a two-AI retroreflected gradiometer.

## Start

Double-click `Start.bat`, or run:

```text
python bragg_gradiometer_gui.py
```

Requires Python with Tkinter, NumPy, SciPy and Matplotlib. If necessary, install the Python packages using:

```text
python -m pip install numpy scipy matplotlib
```

## Parameters

- **Near / Far AI to mirror:** distances in metres, with D_far > D_near >= 0. The baseline is calculated as D_far - D_near.
- **Shape:** Square or Gaussian. A Gaussian input width is the FWHM of optical intensity.
- **Fixed input widths:** splitter and mirror widths are independently adjustable. At zero propagation delay, each pulse input peak is calibrated separately to its ideal pulse area (pi/2 or pi).
- **Fixed far effective mirror:** the mirror field specifies the effective far-AI Rabi width: square overlap duration or Gaussian Rabi FWHM. The common peak is calibrated to an ideal mirror pulse at zero delay using the specified effective width. The splitter command width is selected on the smallest-area solution so that far-AI P_split = P_mirror / 2. For a Gaussian, propagation changes the effective peak and the mirror transfer need not be 100%. The input splitter field is ignored in this mode.
- **T:** centre-to-centre separation of the effective pulses at both AIs.
- Frequency ranges and numerical step / sampling counts may be adjusted. The high-frequency local mean uses a frequency window of width 1/T with 16 points.

## Operation

Click **Calculate theory** or **Run time-domain simulation**. Simulation is optional and runs in the background. Open circles denote numerical results; solid lines are theory. The high-frequency graph shows local means of power, not an extra physical filter. Use **Export figure and CSV** to save the plot and frequency-response powers. The geometry drawing is schematic, not to scale.

The pulse panel shows the input and reflected intensities at the far AI, and the effective Rabi envelopes at both AIs. Intensities and Rabi rates are each normalised to their respective input peak. The free-evolution intervals in the pulse and sensitivity panels are compressed for display only.

## Model and conventions

The input is a small optical laser-frequency modulation, referenced at the far-AI incident beam. Both frequency quadratures are used. Each single-AI response is normalised by its own low-frequency optical-phase scale, 2 delta-k D_i. The complex difference is computed before normalization and divided by 2 delta-k L = 4 pi L delta-nu / c, with L the AI separation. These reference factors do not divide out the finite-frequency propagation response. When D_near = 0, the individually normalised near-AI response is undefined and omitted, while the differential response remains defined. The source phase delay between the AI locations is retained. The comparison uses the selected Mach-Zehnder path-phase sensitivity, not a complete interferometer contrast or a full experimental readout.

The simulation integrates resonant two-state pulse propagators in the time domain, using 0 and 90 degree inputs and positive/negative modulation amplitudes. For accuracy checks, increase the number of steps and simulation points and compare. Gaussian effective envelopes are numerically truncated at +/- 6 sigma. A selected-path phase becomes ill-defined when the path interference amplitude approaches zero; the program flags sufficiently small denominators.

The model neglects detuning, velocity distribution, wavepacket separation, additional momentum paths, optical cavity response and technical noise. The experiment's RF-to-optical frequency conversion is not modelled. Responses approaching numerical precision should not be interpreted as a physical noise floor.


## Mirror-displacement common-mode residual

The bottom panel displays 10 log10(|H_far - H_near|^2 / ((|H_far|^2 + |H_near|^2)/2)). Both H values refer to the same small mirror displacement, including the single-trip delays D_far/c and D_near/c, and include the selected-path atomic phase response. The common 2k optical factor cancels, so a wavelength is not needed for this ratio. More-negative values mean a smaller residual relative to the single-AI reference.

The low-frequency line is pointwise. The high-frequency line divides the locally averaged residual power by the locally averaged reference power in a 1/T frequency window; this is a display statistic, not a physical filter. The dashed delay-only reference is pointwise. Ratios with negligible reference power are omitted. Simulated points use two orthogonal small mirror-displacement inputs and a separate pulse evolution for each AI. The export also writes a separate `_mirror_rejection.csv` file.

The mirror plot is a selected-two-path phase model; it does not include complete output-state readout, spatial path separation, wave-packet overlap or a measured mirror noise spectrum. In strongly mismatched pulses, the complete two-state fringe response can differ substantially from the selected-path result. Do not interpret the plotted ratio as a verified experimental noise floor or complete-output rejection.

The dashed black line in both frequency-response panels is the ideal instantaneous-pulse single-AI reference, |H|^2 = 16 sin^4(pi f T). The low-frequency panel shows the pointwise value; its mean over the high-frequency 1/T window is 6. The reference is also exported in the response CSV.
