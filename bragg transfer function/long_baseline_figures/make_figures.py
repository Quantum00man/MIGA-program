"""Reproduce fixed-input free-space Bragg figures (SI units internally)."""
from pathlib import Path
import sys
import csv
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(Path.home() / '.codex/skills/nature-figure/scripts'))
sys.path.insert(0, str(HERE))
from audit_panel_alignment import require_matplotlib_panel_alignment
from bragg_transfer_function_propagation_ui import (
    C_LIGHT, PropagationParameters, _input_omega_from_width, build_schedule,
    _fringe_slope, atom_phase_transfer_function, delay_phase_transfer,
    frequency_noise_transfer_function,
)

plt.rcParams.update({'font.family': 'sans-serif', 'font.sans-serif': ['DejaVu Sans'], 'font.size': 9,
                     'axes.labelsize': 9, 'axes.titlesize': 9,
                     'xtick.labelsize': 8, 'ytick.labelsize': 8,
                     'legend.fontsize': 8, 'pdf.fonttype': 42, 'svg.fonttype': 'none',
                     'axes.spines.top': False, 'axes.spines.right': False})
plt.rcParams['svg.fonttype'] = 'none'
plt.rcParams['pdf.fonttype'] = 42
DIST = (6., 150., 3000.)
COLORS = ('#0072B2', '#D55E00', '#009E73')
SHAPES = ('Square', 'Gaussian')
WIDTHS = (30e-6, 60e-6)
T = .25

def params(shape, distance):
    return PropagationParameters(1, _input_omega_from_width(shape, WIDTHS[0], np.pi/2),
        _input_omega_from_width(shape, WIDTHS[1], np.pi), T, distance, shape, 'B: fixed input')

def save(fig, name):
    fig.canvas.draw()
    if len(fig.axes) > 1:
        require_matplotlib_panel_alignment(fig, json_out=HERE / (name + '.alignment.json'),
                                            tolerance_pt=1.5, gutter_tolerance_pt=1.5, strict=True)
    fig.savefig(HERE / (name + '.pdf'), dpi=600)
    fig.savefig(HERE / (name + '.svg'))
    fig.savefig(HERE / (name + '.png'), dpi=300)
    plt.close(fig)

def overlap(index):
    width = WIDTHS[index]
    fig, axes = plt.subplots(2, 3, figsize=(7.2, 4.5), sharex=True, sharey=True)
    fig.subplots_adjust(left=.10, right=.98, bottom=.24, top=.91, wspace=.17, hspace=.27)
    for row, shape in enumerate(SHAPES):
        for col, distance in enumerate(DIST):
            ax = axes[row,col]
            pulse = build_schedule(params(shape,distance))[index]
            delay = 2*distance/C_LIGHT
            time = np.linspace(-90e-6, 110e-6, 4001)
            if shape == 'Square':
                forward = (np.abs(time) <= width/2).astype(float)
                reflected = (np.abs(time-delay) <= width/2).astype(float)
            else:
                sigma = width/(2*np.sqrt(2*np.log(2)))
                forward = np.exp(-time*time/(2*sigma*sigma))
                reflected = np.exp(-(time-delay)**2/(2*sigma*sigma))
                forward[np.abs(time)>6*sigma] = 0
                reflected[np.abs(time-delay)>6*sigma] = 0
            # Omega/input peak = sqrt(I_forward I_reflected / I_peak^2).
            effective = np.sqrt(forward*reflected)
            ax.plot(time*1e6, forward, color='#777777', lw=1, label='Incident intensity')
            ax.plot(time*1e6, reflected, color='#999999', lw=1, ls='--', label='Reflected intensity')
            ax.plot(time*1e6, effective, color='#0072B2', lw=1.8, label='Effective Rabi envelope')
            ax.set_xlim(-85,105); ax.set_ylim(-.04,1.10)
            ax.set_title(f'{shape},  L = {distance:g} m', pad=7)
            ax.text(.02,.93, chr(ord('a')+row*3+col), transform=ax.transAxes,
                    va='top', fontweight='bold')
            if col == 0: ax.set_ylabel('Normalized amplitude')
    fig.supxlabel('Time relative to incident center (µs)', y=.12, fontsize=9)
    fig.legend(handles=[Line2D([0],[0],color='#777777',lw=1,label='Incident intensity'),
        Line2D([0],[0],color='#999999',lw=1,ls='--',label='Reflected intensity'),
        Line2D([0],[0],color='#0072B2',lw=1.8,label='Effective Rabi envelope')],
        loc='lower center', bbox_to_anchor=(.5,.025), ncol=3, frameon=False)
    save(fig, f'01_overlap_{30 if index==0 else 60}us')

def area():
    distances = np.linspace(0, 3500, 701)
    fig, ax = plt.subplots(figsize=(6.8,3.8))
    fig.subplots_adjust(left=.12, right=.97, bottom=.28, top=.95)
    rows = []
    for shape, color in zip(SHAPES, ('#0072B2','#D55E00')):
        for idx, ls in ((0,'-'),(1,'--')):
            vals = [build_schedule(params(shape, d))[idx].effective_area/np.pi for d in distances]
            ax.plot(distances/1000, vals, color=color, ls=ls, lw=1.8,
                    label=f'{shape}, '+ ('π/2 pulse' if idx==0 else 'π pulse'))
            rows.extend(zip([shape]*len(distances),[idx]*len(distances),distances,vals))
    for d in DIST:
        ax.axvline(d/1000,color='#b5b5b5',lw=.7,zorder=0)
    ax.set(xlabel='Atom–reflector distance L (km)',ylabel='Effective pulse area / π',xlim=(0,3.5),ylim=(0,1.08))
    ax.legend(frameon=False, loc='upper center', bbox_to_anchor=(.5,-.20), ncol=2)
    save(fig,'03_pulse_area_vs_distance')
    with (HERE/'pulse_area_data.csv').open('w',newline='',encoding='utf-8') as f:
        w=csv.writer(f); w.writerow(['shape','pulse_index_0_half_1_pi','distance_m','effective_area_over_pi']); w.writerows(rows)

def transfer():
    # Exact response at low f; high-frequency panel shows RMS across one 1/T fringe.
    low = np.geomspace(.1,10,750)
    high = np.geomspace(10,100000,600)
    offsets = (np.arange(32)+.5)/32*4-2
    sample = (high[:,None]+offsets).ravel()
    fig, axes = plt.subplots(1,2,figsize=(7.2,3.6))
    fig.subplots_adjust(left=.11,right=.98,bottom=.22,top=.91,wspace=.31)
    diagnostics=[]; data=[]
    for shape, ls in zip(SHAPES,('-','--')):
        for d,color in zip(DIST,COLORS):
            p=params(shape,d); pulses=build_schedule(p); slope=_fringe_slope(pulses)
            def calc(freq):
                h=atom_phase_transfer_function(freq,p,pulses)
                return frequency_noise_transfer_function(freq,h*delay_phase_transfer(freq,p.delay))
            hlo=np.abs(calc(low))
            hhi=np.sqrt(np.mean(np.abs(calc(sample).reshape(-1,32))**2,axis=1))
            axes[0].loglog(low,hlo,ls=ls,color=color,lw=1.3)
            axes[1].loglog(high,hhi,ls=ls,color=color,lw=1.3)
            diagnostics.append([shape,d,p.delay*1e6,pulses[0].effective_area/np.pi,pulses[1].effective_area/np.pi,slope])
            data.extend((shape,d,'exact',x,y) for x,y in zip(low,hlo))
            data.extend((shape,d,'rms_4Hz',x,y) for x,y in zip(high,hhi))
            print(shape,d,'slope',slope,'areas/pi',pulses[0].effective_area/np.pi,pulses[1].effective_area/np.pi,flush=True)
    for i,ax in enumerate(axes):
        ax.set_xlabel('Fourier frequency (Hz)')
        ax.set_ylabel('Frequency-noise response |Hν| (rad/Hz)')
        ax.text(0,1.04,chr(ord('a')+i),transform=ax.transAxes,va='bottom',fontweight='bold')
        ax.grid(which='major',alpha=.15,lw=.5)
    axes[0].set_title('Exact response'); axes[1].set_title('Local RMS response (4 Hz window)')
    handles=[Line2D([0],[0],color=c,lw=1.5,label=f'{d:g} m') for c,d in zip(COLORS,DIST)]
    handles += [Line2D([0],[0],color='#333',ls=ls,lw=1.4,label=shape) for ls,shape in zip(('-','--'),SHAPES)]
    fig.legend(handles=handles,loc='lower center',bbox_to_anchor=(.5,.015),ncol=5,frameon=False)
    save(fig,'02_frequency_noise_transfer')
    with (HERE/'transfer_data.csv').open('w',newline='',encoding='utf-8') as f:
        w=csv.writer(f);w.writerow(['shape','distance_m','estimator','frequency_Hz','response_rad_per_Hz']);w.writerows(data)
    with (HERE/'diagnostics.csv').open('w',newline='',encoding='utf-8') as f:
        w=csv.writer(f);w.writerow(['shape','distance_m','round_trip_delay_us','half_area_over_pi','pi_area_over_pi','signed_fringe_slope']);w.writerows(diagnostics)

if __name__=='__main__':
    overlap(0); overlap(1); area(); transfer()
