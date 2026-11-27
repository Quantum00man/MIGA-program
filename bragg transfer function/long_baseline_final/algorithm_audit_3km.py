"""Read-only diagnostic: total-output response versus isolated MZ path pair.

The selected-path result assumes resonant two-state pulses, identical first and
last pulse areas, and only the two selected histories contributing to the
reported fringe. It is not a complete spatial or multi-momentum simulation.
"""
import numpy as np
from make_figures import params, build_schedule, _fringe_slope
from bragg_transfer_function_propagation_ui import _rotation, atom_phase_transfer_function


def main_path_sensitivity(times, pulses):
    """Relative phase response of the two Mach-Zehnder paths, sign as in UI."""
    t = np.asarray(times, dtype=float)
    a = pulses[0].effective_area
    b = pulses[1].effective_area
    s = np.zeros_like(t)
    s[(t >= pulses[0].end) & (t < pulses[1].start)] = 1.0
    s[(t >= pulses[1].end) & (t < pulses[2].start)] = -1.0
    for j, p in enumerate(pulses):
        mask = (t >= p.start) & (t <= p.end)
        theta = p.accumulated_area(t[mask])
        if j == 0:
            s[mask] = np.sin(theta) / np.sin(a)
        elif j == 1:
            s[mask] = np.sin(b / 2 - theta) / np.sin(b / 2)
        else:
            s[mask] = -np.sin(a - theta) / np.sin(a)
    return s


def main_path_probability(pulses, phases, step_time=None, step_size=0.0):
    """Coherent probability of only histories 0→0→1→1 and 0→1→0→1."""
    ops = []
    for p, phase in zip(pulses, phases):
        before = p.effective_area if step_time is None else float(p.accumulated_area(np.array([step_time]))[0])
        ops.append(_rotation(p.effective_area - before, phase + step_size) @ _rotation(before, phase))
    first, middle, last = ops
    a = last[1, 1] * middle[1, 0] * first[0, 0]
    b = last[1, 0] * middle[0, 1] * first[1, 0]
    return float(abs(a + b) ** 2)


def main_path_transfer(frequency, pulses, order=512):
    """Fourier transform of the path-pair sensitivity; free intervals exact."""
    freq = np.asarray(frequency, dtype=float)
    omega = 2 * np.pi * freq
    result = np.zeros(freq.size, dtype=complex)
    nodes, weights = np.polynomial.legendre.leggauss(order)
    for p in pulses:
        t = p.effective_center + nodes * p.duration / 2
        weighted_s = weights * main_path_sensitivity(t, pulses) * p.duration / 2
        result += np.exp(-1j * omega[:, None] * t[None, :]) @ weighted_s
    for index, height in ((0, 1.0), (1, -1.0)):
        left, right = pulses[index].end, pulses[index + 1].start
        duration = right - left
        result += height * duration * np.exp(-1j * omega * (left + duration / 2)) * np.sinc(freq * duration)
    return 1j * omega * result


def verify_projected_formula(pulses):
    phases = (0.0, 0.0, np.pi / 2)
    epsilon = 1e-6
    slope = (main_path_probability(pulses, (0, 0, np.pi / 2 + epsilon)) -
             main_path_probability(pulses, (0, 0, np.pi / 2 - epsilon))) / (2 * epsilon)
    times = np.concatenate([np.linspace(p.start, p.end, 41) for p in pulses])
    direct = np.array([
        -(main_path_probability(pulses, phases, t, epsilon) -
          main_path_probability(pulses, phases, t, -epsilon)) / (2 * epsilon * slope)
        for t in times
    ])
    error = np.max(abs(direct - main_path_sensitivity(times, pulses)))
    assert error < 1e-7, error
    return error


def main():
    low_freq = np.array([0.1, 1.0, 2.0, 10.0])
    for shape in ('Square', 'Gaussian'):
        ideal = params(shape, 0.0)
        ideal_pulses = build_schedule(ideal)
        probe = np.array([0.1, 1, 2, 100, 10000])
        independent = main_path_transfer(probe, ideal_pulses)
        reference = atom_phase_transfer_function(probe, ideal, ideal_pulses)
        ideal_error = np.max(abs(independent - reference))
        assert ideal_error < 1e-6, ideal_error

        p = params(shape, 3000.0)
        pulses = build_schedule(p)
        check = verify_projected_formula(pulses)
        center = pulses[1].effective_center
        offsets = np.r_[np.linspace(0, 50e-6, 50), 0.1]
        symmetry = np.max(abs(main_path_sensitivity(center-offsets, pulses) +
                              main_path_sensitivity(center+offsets, pulses)))
        assert symmetry < 1e-7, symmetry
        a, b = pulses[0].effective_area, pulses[1].effective_area
        amplitude = .5 * np.sin(a)**2 * np.sin(b/2)**2
        print(f'\n{shape} L=3000 m: a/pi={a/np.pi:.7f}, b/pi={b/np.pi:.7f}')
        print(f'  transition probabilities: splitter={np.sin(a/2)**2:.7f}, mirror={np.sin(b/2)**2:.7f}')
        print(f'  main path pair probability-fringe amplitude={amplitude:.7f} (ideal=0.5)')
        print(f'  current total-output fringe slope={_fringe_slope(pulses):.7f}')
        print(f'  sensitivity formula error={check:.3g}; time-reflection error={symmetry:.3g}; ideal-limit error={ideal_error:.3g}')
        new = abs(main_path_transfer(low_freq, pulses))**2
        old = abs(atom_phase_transfer_function(low_freq, p, pulses))**2
        for f, n, o in zip(low_freq, new, old):
            print(f'  {f:g} Hz: main |H|^2={n:.9g}; current total |H|^2={o:.9g}')
        for f in (100.0, 10000.0, 20000.0, 40000.0):
            sample = f + (np.arange(16) + .5) * .25 - 2
            h512 = main_path_transfer(sample, pulses, 512)
            h768 = main_path_transfer(sample, pulses, 768)
            assert np.max(abs(h512 - h768)) < 1e-7
            print(f'  {f:g} Hz: main 4 Hz mean |H|^2={np.mean(abs(h768)**2):.8g}')


if __name__ == '__main__':
    main()
