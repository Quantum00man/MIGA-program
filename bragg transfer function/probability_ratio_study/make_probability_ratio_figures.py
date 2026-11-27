"""Resonant two-state 1:2 transfer-probability design exploration.

All calculations are deterministic model outputs, not experimental data.
The 25% / 50% example does not represent an ideal mirror pulse.
"""
from pathlib import Path
from dataclasses import replace
import csv
import math
import sys
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'long_baseline_final'))
from make_figures import params,build_schedule,C_LIGHT
from algorithm_audit_3km import main_path_sensitivity,main_path_transfer
sys.path.insert(0,str(Path.home()/'.codex/skills/nature-figure/scripts'))
from audit_panel_alignment import require_matplotlib_panel_alignment

plt.rcParams.update({'font.family':'sans-serif','font.sans-serif':['DejaVu Sans'],
 'font.size':9,'axes.labelsize':9,'axes.titlesize':9,'xtick.labelsize':8,
 'ytick.labelsize':8,'legend.fontsize':8,'pdf.fonttype':42,'svg.fonttype':'none',
 'axes.spines.top':False,'axes.spines.right':False})
DIST=(150.,1000.,3000.)
SHAPES=('Square','Gaussian')
DIST_COLORS=('#0072B2','#D55E00','#009E73')
SHAPE_COLORS={'Square':'#0072B2','Gaussian':'#D55E00'}
P_SPLIT=.25
P_MIRROR=.50
TAU_SPLIT=30e-6
TAU_MIRROR=60e-6

def area_for_probability(p):
    """Lowest positive pulse area on the monotonic Rabi branch."""
    return 2*np.arcsin(np.sqrt(p))

def overlap_area_per_peak(shape,width,distance):
    """Integral of sqrt(I(t)I(t-delay))/Ipeak in seconds; ±6 sigma truncation."""
    delay=2*distance/C_LIGHT
    width=np.asarray(width,float)
    if shape=='Square':
        return np.maximum(width-delay,0.)
    sigma=width/(2*np.sqrt(2*np.log(2)))
    half=6*sigma-delay/2
    edge=np.maximum(half,0)/(np.sqrt(2)*sigma)
    erf=np.fromiter((math.erf(float(x)) for x in edge.ravel()),float,count=edge.size).reshape(edge.shape)
    return np.exp(-delay**2/(8*sigma**2))*sigma*np.sqrt(2*np.pi)*erf

def required_peak(shape,width,distance,p):
    integral=overlap_area_per_peak(shape,width,distance)
    return np.divide(area_for_probability(p),integral,
                     out=np.full_like(integral,np.nan,dtype=float),where=integral>0)

def compensated_pulses(shape,distance):
    p=params(shape,distance)
    raw=build_schedule(p)
    out=[]
    for pulse,target in zip(raw,(P_SPLIT,P_MIRROR,P_SPLIT)):
        area=area_for_probability(target)
        scale=area/pulse.effective_area
        out.append(replace(pulse,effective_area=float(area),
                           effective_peak_omega=pulse.effective_peak_omega*scale,
                           area_scale=scale))
    return p,out

def save(fig,name):
    fig.canvas.draw()
    require_matplotlib_panel_alignment(fig,json_out=HERE/(name+'.alignment.json'),
        tolerance_pt=1.5,gutter_tolerance_pt=1.5,strict=True)
    fig.savefig(HERE/(name+'.pdf'),dpi=600)
    fig.savefig(HERE/(name+'.svg'))
    fig.savefig(HERE/(name+'.png'),dpi=300)
    plt.close(fig)

def probability_design():
    probs=np.linspace(.001,.5,500)
    fig,axes=plt.subplots(1,2,figsize=(7.2,3.8),sharey=True)
    fig.subplots_adjust(left=.10,right=.98,bottom=.31,top=.89,wspace=.17)
    rows=[]
    for i,shape in enumerate(SHAPES):
        ax=axes[i]
        for distance,color in zip(DIST,DIST_COLORS):
            for label,width,factor,ls in [('Splitter',TAU_SPLIT,1.,'-'),('Mirror',TAU_MIRROR,2.,'--')]:
                area=overlap_area_per_peak(shape,np.array([width]),distance)[0]
                vals=area_for_probability(factor*probs)/area/(2*np.pi*1e3)
                ax.plot(100*probs,vals,color=color,ls=ls,lw=1.3)
                rows.extend((shape,distance,label,float(x),float(factor*x),float(y))
                            for x,y in zip(probs,vals))
        ax.axvline(25,color='#777777',lw=.7,ls=':')
        ax.set(xlim=(0,50),ylim=(0,28),xlabel='Splitter transition probability (%)')
        ax.set_title(shape,pad=8)
        ax.text(0,1.04,chr(ord('a')+i),transform=ax.transAxes,va='bottom',fontweight='bold')
        if i==0: ax.set_ylabel('Required input peak Ω / 2π (kHz)')
    handles=[Line2D([0],[0],color=c,lw=1.4,label=f'{d:g} m') for c,d in zip(DIST_COLORS,DIST)]
    handles += [Line2D([0],[0],color='#333',lw=1.2,ls=ls,label=lab)
                for ls,lab in [('-','Splitter, 30 µs'),('--','Mirror, 60 µs')]]
    fig.legend(handles=handles,loc='lower center',bbox_to_anchor=(.5,.025),ncol=3,frameon=False)
    save(fig,'01_probability_ratio_vs_intensity')
    with (HERE/'01_probability_design.csv').open('w',newline='',encoding='utf-8') as f:
        w=csv.writer(f);w.writerow(['shape','distance_m','pulse','splitter_probability','pulse_probability','required_input_peak_rabi_kHz']);w.writerows(rows)

def duration_design():
    widths=np.linspace(15e-6,120e-6,1000)
    fig,axes=plt.subplots(3,2,figsize=(7.2,6.7),sharex=True,sharey=True)
    fig.subplots_adjust(left=.105,right=.98,bottom=.14,top=.95,wspace=.17,hspace=.34)
    rows=[]
    for row,distance in enumerate(DIST):
        for col,shape in enumerate(SHAPES):
            ax=axes[row,col]
            if shape=='Square' and 2*distance/C_LIGHT*1e6>15:
                ax.axvspan(15,2*distance/C_LIGHT*1e6,color='#eeeeee',zorder=0)
            for label,prob,color,ls,width0 in [('Splitter',P_SPLIT,'#0072B2','-',TAU_SPLIT),('Mirror',P_MIRROR,'#D55E00','--',TAU_MIRROR)]:
                vals=required_peak(shape,widths,distance,prob)/(2*np.pi*1e3)
                visible=np.where(vals<=65,vals,np.nan)
                ax.plot(widths*1e6,visible,color=color,ls=ls,lw=1.35)
                v0=required_peak(shape,np.array([width0]),distance,prob)[0]/(2*np.pi*1e3)
                ax.plot(width0*1e6,v0,marker='o',ms=3.8,color=color)
                rows.extend((shape,distance,label,prob,float(w*1e6),float(v)) for w,v in zip(widths,vals))
            ax.set(xlim=(15,120),ylim=(0,65),title=f'{shape}  |  L = {distance:g} m')
            ax.text(0,1.04,chr(ord('a')+row*2+col),transform=ax.transAxes,va='bottom',fontweight='bold')
            if col==0: ax.set_ylabel('Input peak Ω / 2π (kHz)')
            if row==2: ax.set_xlabel('Input pulse duration / FWHM (µs)')
    fig.legend(handles=[Line2D([0],[0],color='#0072B2',label='Splitter: 25%'),
                        Line2D([0],[0],color='#D55E00',ls='--',label='Mirror: 50%'),
                        Line2D([0],[0],marker='o',color='#555',ls='none',label='30 / 60 µs'),
                        Patch(facecolor='#eeeeee',label='No square overlap')],
               loc='lower center',bbox_to_anchor=(.5,.015),ncol=2,frameon=False)
    save(fig,'02_duration_intensity_tradeoff')
    with (HERE/'02_duration_tradeoff.csv').open('w',newline='',encoding='utf-8') as f:
        w=csv.writer(f);w.writerow(['shape','distance_m','pulse','target_probability','input_width_us','required_input_peak_rabi_kHz']);w.writerows(rows)

def response():
    fig,axes=plt.subplots(2,3,figsize=(7.2,4.8),sharex='row',sharey='row')
    fig.subplots_adjust(left=.105,right=.98,bottom=.19,top=.91,wspace=.18,hspace=.39)
    rows=[]; diag=[]
    for col,d in enumerate(DIST):
        for shape in SHAPES:
            p,ps=compensated_pulses(shape,d)
            a,b=ps[0].effective_area,ps[1].effective_area
            assert np.allclose([np.sin(a/2)**2,np.sin(b/2)**2],[P_SPLIT,P_MIRROR],atol=1e-13)
            for q,width in zip(ps[:2],(TAU_SPLIT,TAU_MIRROR)):
                expected=overlap_area_per_peak(shape,np.array([width]),d)[0]
                assert np.isclose(q.raw_area/q.input_omega,expected,rtol=1e-10)
            tt=np.unique(np.concatenate([np.array([ps[0].start-100e-6]),
                 *[np.linspace(q.start,q.end,301) for q in ps],
                 np.array([(ps[0].end+ps[1].start)/2,(ps[1].end+ps[2].start)/2,
                           ps[2].end+100e-6])]))
            sens=main_path_sensitivity(tt,ps)
            axes[0,col].plot(tt*1e3,sens,color=SHAPE_COLORS[shape],ls='-' if shape=='Square' else '--',lw=1.25)
            centers=np.geomspace(20,99990,350)
            offs=(np.arange(16)+.5)*.25-2
            hf=main_path_transfer((centers[:,None]+offs).ravel(),ps,order=512).reshape(-1,16)
            power=np.mean(abs(hf)**2,axis=1)
            power=np.where(power>=1e-10,power,np.nan)
            axes[1,col].loglog(centers,power,color=SHAPE_COLORS[shape],ls='-' if shape=='Square' else '--',lw=1.25)
            # At 20 kHz compare two quadrature orders, independent of plot resolution.
            probe=np.array([20000.])
            assert abs(main_path_transfer(probe,ps,512)[0]-main_path_transfer(probe,ps,768)[0])<1e-7
            diag.append((shape,d,ps[0].area_scale,ps[1].area_scale,
                ps[0].input_omega*ps[0].area_scale/(2*np.pi*1000),
                ps[1].input_omega*ps[1].area_scale/(2*np.pi*1000),
                .5*np.sin(a)**2*np.sin(b/2)**2))
            rows.extend((shape,d,'sensitivity',float(x),float(y)) for x,y in zip(tt,sens))
            rows.extend((shape,d,'mean_power_transfer',float(x),float(y)) for x,y in zip(centers,power))
        for row in (0,1):
            ax=axes[row,col]; ax.set_title(f'L = {d:g} m',pad=8)
            ax.text(0,1.04,chr(ord('a')+row*3+col),transform=ax.transAxes,va='bottom',fontweight='bold')
        axes[0,col].set(xlim=(-5,505),ylim=(-1.15,1.15))
        axes[0,col].set_xticks([0,250,500],['0','T','2T'])
        axes[1,col].set(xlim=(20,1e5),ylim=(1e-10,1e2),xlabel='Fourier frequency (Hz)')
        if col==0:
            axes[0,col].set_ylabel('Main-path sensitivity')
            axes[1,col].set_ylabel('Local mean of |H|²')
    fig.legend(handles=[Line2D([0],[0],color=SHAPE_COLORS[s],ls='-' if s=='Square' else '--',label=s) for s in SHAPES],
               loc='lower center',bbox_to_anchor=(.5,.012),ncol=2,frameon=False)
    save(fig,'03_main_path_response_25_50')
    with (HERE/'03_main_path_response.csv').open('w',newline='',encoding='utf-8') as f:
        w=csv.writer(f);w.writerow(['shape','distance_m','view','time_s_or_frequency_Hz','sensitivity_or_mean_power']);w.writerows(rows)
    with (HERE/'03_compensation_values.csv').open('w',newline='',encoding='utf-8') as f:
        w=csv.writer(f);w.writerow(['shape','distance_m','splitter_scale','mirror_scale','input_splitter_peak_rabi_kHz','input_mirror_peak_rabi_kHz','main_path_probability_fringe_amplitude']);w.writerows(diag)
    print('Compensation at 25% / 50%:',diag)

def low_frequency_response():
    fig,axes=plt.subplots(1,3,figsize=(7.2,3.4),sharex=True,sharey=True)
    fig.subplots_adjust(left=.105,right=.98,bottom=.24,top=.87,wspace=.17)
    output=[]
    for col,d in enumerate(DIST):
        ax=axes[col]
        for shape in SHAPES:
            _,ps=compensated_pulses(shape,d)
            def power(f): return np.abs(main_path_transfer(np.asarray(f),ps,order=256))**2
            grid=np.linspace(.1,20,2501)
            v=power(grid)
            k=np.flatnonzero((v[1:-1]<v[:-2])&(v[1:-1]<v[2:]))+1
            left,right=grid[k-1].copy(),grid[k+1].copy()
            for _ in range(5):
                z=left[:,None]+(right-left)[:,None]*np.linspace(0,1,17)
                pos=np.argmin(power(z.ravel()).reshape(z.shape),axis=1)
                ii=np.arange(len(pos))
                left=z[ii,np.maximum(0,pos-1)];right=z[ii,np.minimum(16,pos+1)]
            mids=(left+right)/2
            offsets=np.geomspace(1e-7,.015,36)
            focus=np.r_[mids,(mids[:,None]-offsets).ravel(),(mids[:,None]+offsets).ravel()]
            focus=focus[(focus>=.1)&(focus<=20)]
            freq=np.unique(np.r_[grid,focus]); values=power(freq)
            ax.loglog(freq,values,color=SHAPE_COLORS[shape],ls='-' if shape=='Square' else '--',lw=1.2,rasterized=True)
            output.extend((shape,d,float(x),float(y)) for x,y in zip(freq,values))
        ax.set(xlim=(.1,20),ylim=(1e-10,1e2),xlabel='Fourier frequency (Hz)',title=f'L = {d:g} m')
        ax.text(0,1.04,chr(ord('a')+col),transform=ax.transAxes,va='bottom',fontweight='bold')
        if col==0: ax.set_ylabel('Main-path |H|²')
    fig.legend(handles=[Line2D([0],[0],color=SHAPE_COLORS[s],ls='-' if s=='Square' else '--',label=s) for s in SHAPES],
               loc='lower center',bbox_to_anchor=(.5,.015),ncol=2,frameon=False)
    save(fig,'04_main_path_low_frequency_25_50')
    with (HERE/'04_main_path_low_frequency.csv').open('w',newline='',encoding='utf-8') as f:
        w=csv.writer(f);w.writerow(['shape','distance_m','frequency_Hz','main_path_power_transfer']);w.writerows(output)

if __name__=='__main__':
    probability_design();duration_design();response();low_frequency_response()
