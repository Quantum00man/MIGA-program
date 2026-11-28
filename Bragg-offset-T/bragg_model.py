"""Rb-87 Bragg offset temperature calculator. Run: python bragg_gui.py"""
import csv
import json
import math
import threading
import traceback
from dataclasses import asdict, dataclass, replace
from pathlib import Path

import numpy as np
from scipy.constants import c, epsilon_0, hbar, Boltzmann
from scipy.optimize import brentq, minimize_scalar
from scipy.signal import find_peaks
from scipy.special import ndtri
from scipy.stats import qmc

MASS = 1.44316060e-25
LAMBDA = 780.241209686e-9
D_REDUCED = 3.58424e-29  # electronic reduced D2 dipole, C m
# Excited state frequencies relative to F'=2, MHz. Steck Rb-87 D2 data.
EXCITED_MHZ = {0: -229.1628, 1: -156.9470, 2: 0.0, 3: 266.6500}
# Squared sigma+ dipoles, in units of the squared electronic reduced matrix element.
STRENGTHS = {1: {1: 5/24, 2: 1/8}, 2: {1: 1/120, 2: 1/8, 3: 1/5}}

@dataclass
class Parameters:
    ground_F: int = 1
    temperature_uK: float = 2.6
    temperature_sigma_uK: float = 0.151
    longitudinal_nK: float = 50.0
    initial_sigma_mm: float = 0.5
    flight_ms: float = 400.0
    separation_ms: float = 10.0
    waist_mm: float = 12.0
    offset_x_mm: float = 0.0
    offset_y_mm: float = 0.0
    incident_mW: float = 75.0
    reflected_mW: float = 75.0
    detuning_GHz: float = 5.0
    two_photon_detuning_kHz: float = 0.0
    pulse_shape: str = 'Blackman'
    pulse1_us: float = 30.0
    pulse2_us: float = 60.0
    pulse3_us: float = 30.0
    measured_A: float = 0.35
    scan_min_uK: float = 1.5
    scan_max_uK: float = 3.7
    scan_points: int = 25
    derivative_step_uK: float = 0.02
    samples: int = 32768
    integration_steps: int = 96
    seed: int = 42

    def validate(self):
        positive = ['temperature_uK','waist_mm','incident_mW','reflected_mW','pulse1_us','pulse2_us','pulse3_us','measured_A','derivative_step_uK']
        for name in positive:
            if not math.isfinite(getattr(self,name)) or getattr(self,name) <= 0:
                raise ValueError(f'{name} must be finite and greater than zero')
        for name in ['temperature_sigma_uK','longitudinal_nK','initial_sigma_mm','flight_ms','separation_ms']:
            if not math.isfinite(getattr(self,name)) or getattr(self,name) < 0:
                raise ValueError(f'{name} must be finite and non-negative')
        if self.ground_F not in (1,2): raise ValueError('Ground F must be 1 or 2')
        if self.pulse_shape not in ('Blackman','Square'): raise ValueError('Unknown pulse shape')
        if not 0 < self.measured_A <= 1: raise ValueError('Measured A must be between 0 and 1')
        if self.scan_min_uK < 0 or self.scan_max_uK <= self.scan_min_uK: raise ValueError('Invalid scan limits')
        if not 3 <= self.scan_points <= 301: raise ValueError('Scan points must be 3 to 301')
        if not 64 <= self.samples <= 262144: raise ValueError('Samples must be 64 to 262144')
        if not 16 <= self.integration_steps <= 2000: raise ValueError('Integration steps must be 16 to 2000')
        if self.derivative_step_uK >= self.temperature_uK: raise ValueError('Derivative step must be smaller than the reference temperature')
        if self.flight_ms < self.separation_ms: raise ValueError('First pulse occurs before initial cloud time')
        for value in asdict(self).values():
            if isinstance(value, float) and not math.isfinite(value): raise ValueError('All numerical values must be finite')
        if min(abs(self.detuning_GHz*1000 - EXCITED_MHZ[f]) for f in STRENGTHS[self.ground_F]) < 100:
            raise ValueError('Detuning is too close to a D2 hyperfine resonance (<100 MHz); far-detuned model is invalid')
        durations = [pulse_duration(self.pulse_shape,x)*1e-6 for x in (self.pulse1_us,self.pulse2_us,self.pulse3_us)]
        if self.separation_ms*1e-3 <= max((durations[0]+durations[1])/2,(durations[1]+durations[2])/2):
            raise ValueError('Pulse supports overlap; increase T or reduce pulse widths')


def pulse_duration(shape, fwhm_us):
    if shape == 'Square': return fwhm_us
    root = brentq(lambda x: 0.42 + 0.5*np.cos(2*np.pi*x) + 0.08*np.cos(4*np.pi*x) - 0.5, 0, 0.5)
    return fwhm_us/(2*root)


def coupling(p):
    """Omega_eff = sum Omega_in,e Omega_ref,e /(2 Delta_e), angular rad/s."""
    w=p.waist_mm*1e-3
    i1=2*p.incident_mW*1e-3/(np.pi*w*w)
    i2=2*p.reflected_mW*1e-3/(np.pi*w*w)
    e1=np.sqrt(2*i1/(c*epsilon_0)); e2=np.sqrt(2*i2/(c*epsilon_0))
    terms={}
    for f,s in STRENGTHS[p.ground_F].items():
        delta=2*np.pi*(p.detuning_GHz*1e9-EXCITED_MHZ[f]*1e6)
        terms[f]=D_REDUCED**2*s*e1*e2/(2*hbar*hbar*delta)
    return sum(terms.values()), terms, i1, i2


def unitary(omega, delta, p, width_us):
    """Midpoint-product propagator; H/hbar=(Omega sigma_x + delta sigma_z)/2."""
    n=omega.size
    u00=np.ones(n,dtype=complex); u01=np.zeros(n,dtype=complex)
    u10=np.zeros(n,dtype=complex); u11=np.ones(n,dtype=complex)
    duration=pulse_duration(p.pulse_shape,width_us)*1e-6
    dt=duration/p.integration_steps
    for j in range(p.integration_steps):
        x=(j+0.5)/p.integration_steps-0.5
        shape=1.0 if p.pulse_shape=='Square' else 0.42+0.5*np.cos(2*np.pi*x)+0.08*np.cos(4*np.pi*x)
        o=omega*shape
        freq=np.sqrt(o*o+delta*delta)
        s=np.empty_like(freq); np.divide(np.sin(freq*dt/2),freq,out=s,where=freq!=0); s[freq==0]=dt/2
        co=np.cos(freq*dt/2)
        v00=co-1j*delta*s; v11=co+1j*delta*s; v01=-1j*o*s
        u00,u01,u10,u11=(v00*u00+v01*u10, v00*u01+v01*u11, v01*u00+v11*u10, v01*u01+v11*u11)
    return u00,u01,u10,u11


def random_samples(p):
    # Fixed scrambled Sobol points provide common random numbers across temperatures.
    n=2**int(np.ceil(np.log2(p.samples)))
    z=qmc.Sobol(d=5,scramble=True,seed=p.seed).random_base2(int(np.log2(n)))[:p.samples]
    return ndtri(np.clip(z,1e-12,1-1e-12))


def one_temperature(p,temp,z,omega0):
    sig0=p.initial_sigma_mm*1e-3
    sigv=np.sqrt(Boltzmann*temp*1e-6/MASS)
    vlong=np.sqrt(Boltzmann*p.longitudinal_nK*1e-9/MASS)*z[:,4]
    delta=2*(2*np.pi/LAMBDA)*vlong-2*np.pi*p.two_photon_detuning_kHz*1e3
    t0=p.flight_ms*1e-3; sep=p.separation_ms*1e-3
    x0=sig0*z[:,0]-p.offset_x_mm*1e-3; y0=sig0*z[:,1]-p.offset_y_mm*1e-3
    vx=sigv*z[:,2]; vy=sigv*z[:,3]; w=p.waist_mm*1e-3
    def omega_at(t):
        return omega0*np.exp(-2*((x0+vx*t)**2+(y0+vy*t)**2)/w**2)
    U1=unitary(omega_at(t0-sep),delta,p,p.pulse1_us)
    U2=unitary(omega_at(t0),delta,p,p.pulse2_us)
    U3=unitary(omega_at(t0+sep),delta,p,p.pulse3_us)
    a=np.abs(U1[2])**2; b=np.abs(U2[2])**2; cc=np.abs(U3[2])**2
    offset=np.mean(b+(a+cc-2*a*cc)*(1-2*b))
    # Detected output |+hk>: principal paths 0->0->1->1 and 0->1->0->1.
    path1=U3[3]*U2[2]*U1[0]
    path2=U3[2]*U2[1]*U1[2]
    coherence=np.mean(path1*np.conjugate(path2))
    return float(np.mean(b)),float(offset),complex(coherence)


def calibrate_ensemble_pulses(p, progress=None):
    """First prominent maximum of ensemble-averaged transition versus FWHM.

    Calibrate at the middle pulse on the reference transverse temperature.
    The same spatial/velocity samples are then used for the final simulation.
    Pi/2 durations are half the calibrated pi duration, not a claim of 50% transfer.
    """
    p.validate()
    omega0, _, _, _ = coupling(p)
    if abs(omega0) < 1e-15:
        raise ValueError('Peak two-photon coupling is zero; pulse calibration is impossible')
    z = random_samples(p)
    sig0 = p.initial_sigma_mm * 1e-3
    sigv = np.sqrt(Boltzmann * p.temperature_uK * 1e-6 / MASS)
    t0 = p.flight_ms * 1e-3
    x = sig0*z[:, 0] - p.offset_x_mm*1e-3 + sigv*z[:, 2]*t0
    y = sig0*z[:, 1] - p.offset_y_mm*1e-3 + sigv*z[:, 3]*t0
    omega = omega0*np.exp(-2*(x*x+y*y)/(p.waist_mm*1e-3)**2)
    vlong = np.sqrt(Boltzmann*p.longitudinal_nK*1e-9/MASS)*z[:, 4]
    delta = 2*(2*np.pi/LAMBDA)*vlong-2*np.pi*p.two_photon_detuning_kHz*1e3
    # Peak-resonant pi FWHM provides the search scale, not the answer.
    envelope_area = 1.0 if p.pulse_shape == 'Square' else 0.42*pulse_duration('Blackman', 1.0)
    center_pi_us = np.pi/abs(omega0)/envelope_area*1e6
    max_width_us = 8*center_pi_us
    xs = np.linspace(max(center_pi_us/1000, 1e-5), max_width_us, 121)
    def transfer(width):
        return float(np.mean(np.abs(unitary(omega, delta, p, width)[2])**2))
    ys = np.empty(len(xs))
    for i, width in enumerate(xs):
        ys[i] = transfer(width)
        if progress: progress(0.30*(i+1)/len(xs))
    peaks, _ = find_peaks(ys, prominence=0.002)
    if not len(peaks):
        raise ValueError('No resolved ensemble transfer maximum within 8 times the centre-atom pi width. Check detuning, temperatures and power; no pulse widths were applied.')
    j = int(peaks[0])
    opt = minimize_scalar(lambda width: -transfer(width), bounds=(xs[j-1],xs[j+1]),
                          method='bounded', options={'xatol': max(center_pi_us*1e-5, 1e-7)})
    if not opt.success: raise ValueError('Ensemble pulse calibration did not converge')
    pi_us = float(opt.x)
    effective = replace(p, pulse1_us=pi_us/2, pulse2_us=pi_us, pulse3_us=pi_us/2)
    effective.validate()
    return effective, {'method':'first prominent ensemble-average transfer maximum',
       'reference_temperature_uK':p.temperature_uK, 'fwhm_pi_us':pi_us,
       'fwhm_pi_over_2_us':pi_us/2, 'pi_average_transfer':transfer(pi_us),
       'pi_over_2_average_transfer':transfer(pi_us/2),
       'center_resonant_pi_fwhm_us':center_pi_us,
       'search_max_fwhm_us':max_width_us, 'search_prominence':0.002,
       'pulse_width_ratio':'pi/2 FWHM = pi FWHM / 2'}

def calculate(p, progress=None):
    p.validate(); omega0,terms,i1,i2=coupling(p); z=random_samples(p)
    temps=np.linspace(p.scan_min_uK,p.scan_max_uK,p.scan_points)
    singles=[]; offsets=[]; coherences=[]
    for j,t in enumerate(temps):
        b,o,co=one_temperature(p,t,z,omega0)
        singles.append(b); offsets.append(o); coherences.append(co)
        if progress: progress((j+1)/(p.scan_points+3))
    b0,o0,co0=one_temperature(p,p.temperature_uK,z,omega0)
    _,op,_=one_temperature(p,p.temperature_uK+p.derivative_step_uK,z,omega0)
    _,om,_=one_temperature(p,p.temperature_uK-p.derivative_step_uK,z,omega0)
    slope=(op-om)/(2*p.derivative_step_uK)
    phase=np.linspace(0,2*np.pi,201)
    fringe=o0+2*np.real(co0*np.exp(1j*phase))
    return {'temperatures':temps,'single':np.array(singles),'offset':np.array(offsets),'coherences':np.array(coherences),
            'phase':phase,'fringe':fringe,'single_ref':b0,'offset_ref':o0,'coherence':co0,'slope':slope,
            'phase_noise_mrad':abs(slope)*p.temperature_sigma_uK/(p.measured_A/2)*1000,
            'model_A':4*abs(co0),'omega':omega0,'terms':terms,'I1':i1,'I2':i2}
