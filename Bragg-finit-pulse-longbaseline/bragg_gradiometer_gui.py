"""Bragg long-baseline gradiometer response visualizer.

Free-space retroreflection; resonant two-level approximation; selected MZ
paths. Frequency modulation is referenced at the far-AI incident beam.
Run: python bragg_gradiometer_gui.py
"""
from __future__ import annotations
import csv
from dataclasses import dataclass
from pathlib import Path
import queue
import threading
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

import numpy as np
from scipy.special import erf
from scipy.optimize import brentq
import matplotlib
matplotlib.use('TkAgg')
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
from matplotlib.lines import Line2D

C = 299_792_458.0
FWHM_FACTOR = 2 * np.sqrt(2 * np.log(2))
COLORS = {'far': '#0072B2', 'near': '#D55E00', 'diff': '#7B3294'}
TRUNC = 6.0

@dataclass(frozen=True)
class Config:
    near: float
    far: float
    pulse_shape: str
    mode: str
    split_us: float
    mirror_us: float
    T: float
    low_max: float
    high_min: float
    high_max: float
    simulation_points: int
    steps: int
    epsilon: float = 1e-3

    @property
    def baseline(self): return self.far - self.near

@dataclass(frozen=True)
class Pulse:
    shape: str
    command_width: float
    peak_input: float
    distance: float
    center: float

    @property
    def delay(self): return 2 * self.distance / C
    @property
    def sigma(self): return self.command_width / FWHM_FACTOR
    @property
    def peak(self):
        return self.peak_input if self.shape == 'Square' else self.peak_input*np.exp(-self.delay**2/(8*self.sigma**2))
    @property
    def duration(self):
        return self.command_width-self.delay if self.shape == 'Square' else 2*TRUNC*self.sigma
    @property
    def start(self): return self.center-self.duration/2
    @property
    def end(self): return self.center+self.duration/2
    @property
    def area(self):
        if self.shape == 'Square': return self.peak*self.duration
        return self.peak*self.sigma*np.sqrt(2*np.pi)*erf(TRUNC/np.sqrt(2))
    def omega(self,t):
        t=np.asarray(t)
        if self.shape == 'Square': return self.peak*((t >= self.start)&(t <= self.end))
        return self.peak*np.exp(-.5*((t-self.center)/self.sigma)**2)*((t >= self.start)&(t <= self.end))
    def accumulated(self,t):
        t=np.clip(np.asarray(t),self.start,self.end)
        if self.shape == 'Square': return self.peak*(t-self.start)
        return self.peak*self.sigma*np.sqrt(np.pi/2)*(erf((t-self.center)/(np.sqrt(2)*self.sigma))+erf(TRUNC/np.sqrt(2)))


def calibrated_peak(shape, width, area):
    if shape == 'Square': return area/width
    return area/(width/FWHM_FACTOR*np.sqrt(2*np.pi)*erf(TRUNC/np.sqrt(2)))


def build_pulses(cfg):
    if cfg.near < 0 or cfg.far <= cfg.near: raise ValueError('Distances must satisfy D_far > D_near >= 0.')
    if cfg.split_us <= 0 or cfg.mirror_us <= 0 or cfg.T <= 0: raise ValueError('Pulse widths and T must be positive.')
    if not (0 < cfg.high_min < cfg.high_max) or cfg.low_max <= 0: raise ValueError('Frequency ranges must be positive and increasing.')
    if not (8 <= cfg.simulation_points <= 300 and 64 <= cfg.steps <= 2048): raise ValueError('Simulation points: 8–300; pulse steps: 64–2048.')
    delay=2*cfg.far/C
    mirror_w=cfg.mirror_us*1e-6
    if cfg.mode == 'Fixed input widths':
        widths=np.array([cfg.split_us, cfg.mirror_us, cfg.split_us])*1e-6
        peaks=np.array([calibrated_peak(cfg.pulse_shape,widths[0],np.pi/2), calibrated_peak(cfg.pulse_shape,widths[1],np.pi), calibrated_peak(cfg.pulse_shape,widths[2],np.pi/2)])
    else:
        # Fixed effective far-pulse width; peak is calibrated at zero delay.
        # For a Gaussian, the Rabi envelope has the same FWHM as the input intensity.
        widths=np.empty(3)
        widths[1]=mirror_w+delay if cfg.pulse_shape == 'Square' else mirror_w
        peak=calibrated_peak(cfg.pulse_shape,mirror_w,np.pi)
        peaks=np.repeat(peak,3)
        mirror=Pulse(cfg.pulse_shape,widths[1],peak,cfg.far,0.)
        p_mirror=np.sin(mirror.area/2)**2
        target=2*np.arcsin(np.sqrt(p_mirror/2))
        if target < 1e-10: raise ValueError('Far mirror pulse transfer is essentially zero; splitter matching is ill-defined.')
        if cfg.pulse_shape == 'Square':
            split=delay+target/peak
        else:
            def fun(width): return Pulse('Gaussian',width,peak,cfg.far,0.).area-target
            left=mirror_w*1e-5; right=mirror_w
            while fun(right)<0 and right<1.: right*=2
            if fun(right)<0: raise ValueError('Cannot find a Gaussian splitter width.')
            split=brentq(fun,left,right,xtol=1e-15)
        widths[0]=widths[2]=split
    result={}
    for name,distance in (('far',cfg.far),('near',cfg.near)):
        pulses=[Pulse(cfg.pulse_shape,width,peak,distance,center) for width,peak,center in zip(widths,peaks,(-cfg.T,0.,cfg.T))]
        if any(q.duration<=0 for q in pulses): raise ValueError(f'{name.capitalize()} AI: square pulses do not overlap; increase the input width or select the compensated mode.')
        if pulses[0].end>=pulses[1].start or pulses[1].end>=pulses[2].start: raise ValueError('Pulse envelopes overlap in time; increase T or reduce the pulse widths.')
        a,b=pulses[0].area,pulses[1].area
        if abs(np.sin(a))<1e-5 or abs(np.sin(b/2))<1e-5: raise ValueError(f'{name.capitalize()} AI: selected-path phase is ill-defined near zero interference amplitude.')
        result[name]=pulses
    return result


def sensitivity(t,pulses):
    t=np.asarray(t); q1,q2,q3=pulses; a,b=q1.area,q2.area
    out=np.zeros(t.shape)
    m=(t>=q1.start)&(t<=q1.end);out[m]=np.sin(q1.accumulated(t[m]))/np.sin(a)
    out[(t>q1.end)&(t<q2.start)]=1
    m=(t>=q2.start)&(t<=q2.end);out[m]=np.sin(b/2-q2.accumulated(t[m]))/np.sin(b/2)
    out[(t>q2.end)&(t<q3.start)]=-1
    m=(t>=q3.start)&(t<=q3.end);out[m]=-np.sin(a-q3.accumulated(t[m]))/np.sin(a)
    return out


def atom_transfer(f,pulses,order=128):
    f=np.asarray(f,dtype=float); flat=f.ravel(); out=np.zeros(flat.shape,complex)
    required = max(order, int(np.ceil(4 * np.max(np.abs(flat)) * max(p.duration for p in pulses))) + 64)
    if required > 4096: raise ValueError("Frequency and pulse width require more than 4096 quadrature nodes.")
    nodes,weights=np.polynomial.legendre.leggauss(required)
    a,b=pulses[0].area,pulses[1].area
    for j,p in enumerate(pulses):
        u=nodes*p.duration/2; times=p.center+u; theta=p.accumulated(times)
        if j==0: ds=p.omega(times)*np.cos(theta)/np.sin(a)
        elif j==1: ds=-p.omega(times)*np.cos(b/2-theta)/np.sin(b/2)
        else: ds=p.omega(times)*np.cos(a-theta)/np.sin(a)
        weight=weights*p.duration/2*ds
        for start in range(0,len(flat),512):
            fs=flat[start:start+512]; out[start:start+512]+=np.exp(-2j*np.pi*fs*p.center)*(np.exp(-2j*np.pi*fs[:,None]*u)@weight)
    return out.reshape(f.shape)


def analytic(f,cfg,pulses):
    f=np.asarray(f,dtype=float); L=cfg.baseline
    results={}
    for key,d in (('far',cfg.far),('near',cfg.near)):
        delay=2*d/C
        shift=0 if key=='far' else L/C
        optical=(d/L)*np.exp(-2j*np.pi*f*(shift+delay/2))*np.sinc(f*delay)
        results[key]=optical*atom_transfer(f,pulses[key])
    # Compute the differential while both channels share the 2 delta-k L
    # reference, then normalise each single-AI curve by 2 delta-k D_i.
    results['diff']=results['far']-results['near']
    results['far'] = results['far'] * (L / cfg.far)
    results['near'] = (results['near'] * (L / cfg.near) if cfg.near > 0
                       else np.full(f.shape, np.nan + 1j*np.nan))
    return results


def simulate_channel(f,cfg,pulses,near=False):
    f=np.atleast_1d(np.asarray(f,dtype=float));w=2*np.pi*f;w2=w[None,:]
    L=cfg.baseline;distance=cfg.near if near else cfg.far
    tau=2*distance/C; tau_base=2*L/C;shift=L/C if near else 0.
    signs=np.array([1.,-1.,1.,-1.])[:,None]; phase0=np.array([0.,0.,np.pi/2,np.pi/2])[:,None]
    matrices=[]
    for pulse in pulses:
        n=max(64,int(np.ceil(cfg.steps*pulse.duration/60e-6)))
        n=max(n,int(np.ceil(pulse.duration*cfg.high_max*20)))
        if n>20000: raise ValueError('Numerical simulation requires more than 20000 steps per pulse. Reduce frequency or pulse width.')
        dt=pulse.duration/n; shape=(4,len(f));u00=np.ones(shape,complex);u11=u00.copy();u01=np.zeros(shape,complex);u10=u01.copy()
        for j in range(n):
            t=pulse.start+(j+.5)*dt
            if distance == 0: phase=np.zeros(shape)
            else: phase=signs*cfg.epsilon*(np.sin(w2*(t-shift)+phase0)-np.sin(w2*(t-shift-tau)+phase0))/(w2*tau_base)
            angle=pulse.omega(t)*dt/2; co=np.cos(angle); si=np.sin(angle)
            r01=-1j*si*np.exp(-1j*phase);r10=-1j*si*np.exp(1j*phase)
            v00=co*u00+r01*u10;v01=co*u01+r01*u11;v10=r10*u00+co*u10;v11=r10*u01+co*u11
            u00,u01,u10,u11=v00,v01,v10,v11
        matrices.append((u00,u01,u10,u11))
    p1,p2,p3=matrices; a=p3[3]*p2[2]*p1[0];b=p3[2]*p2[1]*p1[2]
    phase=np.angle(b/a)
    d0=-np.angle(np.exp(1j*(phase[0]-phase[1])))/(2*cfg.epsilon)
    d90=-np.angle(np.exp(1j*(phase[2]-phase[3])))/(2*cfg.epsilon)
    return -d0+1j*d90


def mirror_theory(f,cfg,pulses):
    """Mirror-displacement response divided by the common optical factor 2k."""
    f=np.asarray(f,dtype=float)
    far=atom_transfer(f,pulses['far'])*np.exp(-2j*np.pi*f*cfg.far/C)
    near=atom_transfer(f,pulses['near'])*np.exp(-2j*np.pi*f*cfg.near/C)
    return far,near


def mirror_ratio(far,near,axis=None):
    numerator=abs(far-near)**2
    reference=(abs(far)**2+abs(near)**2)/2
    if axis is not None:
        numerator=np.mean(numerator,axis=axis)
        reference=np.mean(reference,axis=axis)
    # Reject near-zero references: their ratio is poorly conditioned.
    return np.divide(numerator,reference,out=np.full_like(reference,np.nan,dtype=float),where=reference>1e-12)


def simulate_mirror_channel(f,cfg,pulses,distance):
    """Two selected MZ paths; mirror phase is epsilon*cos(w*(t-D/c)+psi)."""
    f=np.atleast_1d(np.asarray(f,dtype=float));w=2*np.pi*f
    signs=np.array([1.,-1.,1.,-1.])[:,None]
    shift=np.array([0.,0.,np.pi/2,np.pi/2])[:,None]
    mats=[]
    for pulse in pulses:
        n=max(64,int(np.ceil(cfg.steps*pulse.duration/60e-6)),int(np.ceil(pulse.duration*cfg.high_max*20)))
        if n>20000: raise ValueError('Mirror simulation requires more than 20000 steps per pulse.')
        dt=pulse.duration/n;shape=(4,len(f))
        u00=np.ones(shape,complex);u11=u00.copy();u01=np.zeros(shape,complex);u10=u01.copy()
        for j in range(n):
            t=pulse.start+(j+.5)*dt
            phase=signs*cfg.epsilon*np.cos(w[None,:]*(t-distance/C)+shift)
            theta=pulse.omega(t)*dt/2;co=np.cos(theta);si=np.sin(theta)
            r01=-1j*si*np.exp(-1j*phase);r10=-1j*si*np.exp(1j*phase)
            v00=co*u00+r01*u10;v01=co*u01+r01*u11
            v10=r10*u00+co*u10;v11=r10*u01+co*u11
            u00,u01,u10,u11=v00,v01,v10,v11
        mats.append((u00,u01,u10,u11))
    p1,p2,p3=mats
    a=p3[3]*p2[2]*p1[0];b=p3[2]*p2[1]*p1[2]
    phase=np.angle(b/a)
    q0=-np.angle(np.exp(1j*(phase[0]-phase[1])))/(2*cfg.epsilon)
    q90=-np.angle(np.exp(1j*(phase[2]-phase[3])))/(2*cfg.epsilon)
    return -q0+1j*q90


def calculate(cfg,run_sim,progress):
    pulses=build_pulses(cfg)
    flo=np.linspace(max(.01,cfg.low_max/3000),cfg.low_max,800)
    fhi=np.geomspace(cfg.high_min,cfg.high_max,360)
    # Shift the window upward at the lower bound so all frequencies stay positive.
    half=1/(2*cfg.T)
    if cfg.high_min<=half: raise ValueError('High-frequency minimum must exceed 1/(2T) for the local averaging window.')
    offsets=((np.arange(16)+.5)/16-.5)/cfg.T
    progress('Calculating analytic response...')
    low=analytic(flo,cfg,pulses)
    hv=analytic((fhi[:,None]+offsets).ravel(),cfg,pulses)
    high={k:np.mean(abs(v.reshape(len(fhi),16))**2,axis=1) for k,v in hv.items()}
    mf,mn=mirror_theory(flo,cfg,pulses)
    mirror_low=mirror_ratio(mf,mn)
    mf,mn=mirror_theory((fhi[:,None]+offsets).ravel(),cfg,pulses)
    mirror_high=mirror_ratio(mf.reshape(len(fhi),16),mn.reshape(len(fhi),16),axis=1)
    sims=None
    if run_sim:
        progress('Simulating two AI pulse sequences; this can take a while...')
        sl=np.linspace(max(.01,cfg.low_max/1000),cfg.low_max,cfg.simulation_points)
        sh=np.geomspace(cfg.high_min,cfg.high_max,cfg.simulation_points)
        hs=(sh[:,None]+offsets).ravel()
        sims={}
        for label,freq in (('low',sl),('high',hs)):
            far=simulate_channel(freq,cfg,pulses['far'])
            near=simulate_channel(freq,cfg,pulses['near'],near=True)
            # Subtract first, with the shared baseline reference, then give
            # each individual AI its own low-frequency optical-phase scale.
            diff = far-near
            far_single = far * cfg.baseline / cfg.far
            near_single = (near * cfg.baseline / cfg.near if cfg.near > 0
                           else np.full(near.shape, np.nan + 1j*np.nan))
            sims[label]={'far':far_single,'near':near_single,'diff':diff}
        sims['flo']=sl;sims['fhi']=sh
        sims['high_power']={k:np.mean(abs(v.reshape(len(sh),16))**2,axis=1) for k,v in sims['high'].items()}
        progress('Simulating mirror displacement at both AI locations...')
        mf=simulate_mirror_channel(sl,cfg,pulses['far'],cfg.far)
        mn=simulate_mirror_channel(sl,cfg,pulses['near'],cfg.near)
        sims['mirror_low']=mirror_ratio(mf,mn)
        mf=simulate_mirror_channel(hs,cfg,pulses['far'],cfg.far)
        mn=simulate_mirror_channel(hs,cfg,pulses['near'],cfg.near)
        sims['mirror_high']=mirror_ratio(mf.reshape(len(sh),16),mn.reshape(len(sh),16),axis=1)
    return cfg,pulses,flo,low,fhi,high,sims,mirror_low,mirror_high


class App:
    def __init__(self,root):
        self.root=root;root.title('Bragg Finite-Pulse Long-Baseline Gradiometer');root.geometry('1560x940')
        self.queue=queue.Queue();self.result=None;self.busy=False
        self.vars={}
        shell=ttk.Frame(root,padding=8);shell.pack(fill='both',expand=True)
        left=ttk.Frame(shell,width=320);left.pack(side='left',fill='y',padx=(0,8));left.pack_propagate(False)
        right=ttk.Frame(shell);right.pack(side='left',fill='both',expand=True)
        title=ttk.Label(left,text='Gradiometer parameters',font=('Segoe UI',13,'bold'));title.pack(anchor='w',pady=(0,7))
        geo=ttk.LabelFrame(left,text='Geometry (m)',padding=7);geo.pack(fill='x',pady=3)
        self.field(geo,'Near AI to mirror','near','2.23');self.field(geo,'Far AI to mirror','far','3002.23')
        self.baseline=tk.StringVar(value='Baseline: 3000 m');ttk.Label(geo,textvariable=self.baseline,font=('Segoe UI',9,'bold')).pack(anchor='w',pady=(3,0))
        self.vars['near'].trace_add('write',self.baseline_changed);self.vars['far'].trace_add('write',self.baseline_changed)
        pulse=ttk.LabelFrame(left,text='Pulse settings',padding=7);pulse.pack(fill='x',pady=3)
        self.combo(pulse,'Shape','shape',['Square','Gaussian'],'Square')
        self.combo(pulse,'Width mode','mode',['Fixed input widths','Fixed far effective mirror'],'Fixed far effective mirror')
        self.field(pulse,'Input splitter width (µs)','split','30')
        self.field(pulse,'Mirror width (µs)','mirror','60')
        ttk.Label(pulse,text='In fixed-far mode: mirror width is the far\neffective Rabi FWHM / square overlap.\nSplitter width is matched automatically.',justify='left',font=('Segoe UI',8)).pack(anchor='w',pady=3)
        calc=ttk.LabelFrame(left,text='Calculation',padding=7);calc.pack(fill='x',pady=3)
        self.field(calc,'Pulse separation T (ms)','T','250')
        self.field(calc,'Low-frequency maximum (Hz)','low','20')
        self.field(calc,'High-frequency minimum (Hz)','hmin','10')
        self.field(calc,'High-frequency maximum (Hz)','hmax','100000')
        self.field(calc,'Simulation points','points','70')
        self.field(calc,'Steps per 60 µs','steps','256')
        buttons=ttk.Frame(left);buttons.pack(fill='x',pady=(8,3))
        self.theory_btn=ttk.Button(buttons,text='Calculate theory',command=lambda:self.start(False));self.theory_btn.pack(fill='x',pady=2)
        self.sim_btn=ttk.Button(buttons,text='Run time-domain simulation',command=lambda:self.start(True));self.sim_btn.pack(fill='x',pady=2)
        self.save_btn=ttk.Button(buttons,text='Export figure and CSV',command=self.export);self.save_btn.pack(fill='x',pady=2)
        self.info=tk.StringVar(value='Ready. Calculate theory to begin.')
        ttk.Label(left,textvariable=self.info,wraplength=290,justify='left').pack(fill='x',pady=(5,0))
        self.fig=Figure(figsize=(11,10),layout='constrained')
        gs=self.fig.add_gridspec(4,2,height_ratios=[.27,1,1,.85])
        self.ax_geo=self.fig.add_subplot(gs[0,:]);self.ax_pulse=self.fig.add_subplot(gs[1,0]);self.ax_s=self.fig.add_subplot(gs[1,1]);self.ax_low=self.fig.add_subplot(gs[2,0]);self.ax_high=self.fig.add_subplot(gs[2,1]);self.ax_mirror=self.fig.add_subplot(gs[3,:])
        self.canvas=FigureCanvasTkAgg(self.fig,master=right);self.canvas.get_tk_widget().pack(fill='both',expand=True)
        NavigationToolbar2Tk(self.canvas,right).update()
        self.fig.text(.5,.5,'Configure parameters and click Calculate theory',ha='center',va='center',color='#777')
        self.canvas.draw_idle();root.after(120,self.poll)

    def field(self,parent,label,key,default):
        row=ttk.Frame(parent);row.pack(fill='x',pady=2);ttk.Label(row,text=label).pack(side='left');v=tk.StringVar(value=default);self.vars[key]=v;ttk.Entry(row,textvariable=v,width=11).pack(side='right')
    def combo(self,parent,label,key,choices,default):
        row=ttk.Frame(parent);row.pack(fill='x',pady=2);ttk.Label(row,text=label).pack(side='left');v=tk.StringVar(value=default);self.vars[key]=v;ttk.Combobox(row,textvariable=v,values=choices,state='readonly',width=23).pack(side='right')
    def baseline_changed(self,*args):
        try:self.baseline.set(f"Baseline: {float(self.vars['far'].get())-float(self.vars['near'].get()):.6g} m")
        except ValueError:self.baseline.set('Baseline: —')
    def config(self):
        v=self.vars
        return Config(float(v['near'].get()),float(v['far'].get()),v['shape'].get(),v['mode'].get(),float(v['split'].get()),float(v['mirror'].get()),float(v['T'].get())*1e-3,float(v['low'].get()),float(v['hmin'].get()),float(v['hmax'].get()),int(v['points'].get()),int(v['steps'].get()))
    def start(self,simulate):
        if self.busy:return
        try:cfg=self.config();build_pulses(cfg)
        except Exception as e:messagebox.showerror('Invalid parameters',str(e));return
        self.busy=True;self.theory_btn.config(state='disabled');self.sim_btn.config(state='disabled')
        def work():
            try:self.queue.put(('result',calculate(cfg,simulate,lambda x:self.queue.put(('status',x)))))
            except Exception as e:self.queue.put(('error',str(e)))
        threading.Thread(target=work,daemon=True).start()
    def poll(self):
        try:
            while True:
                kind,value=self.queue.get_nowait()
                if kind=='status':self.info.set(value)
                elif kind in ('result','error'):
                    self.busy=False;self.theory_btn.config(state='normal');self.sim_btn.config(state='normal')
                    if kind=='result':self.result=value;self.draw(value)
                    else:self.info.set('Calculation failed.');messagebox.showerror('Calculation error',value)
        except queue.Empty:pass
        self.root.after(120,self.poll)
    def draw(self,result):
        cfg,pulses,flo,low,fhi,high,sims,mirror_low,mirror_high=result
        self.fig.texts.clear()
        for ax in (self.ax_geo,self.ax_pulse,self.ax_s,self.ax_low,self.ax_high,self.ax_mirror):ax.clear()
        ax=self.ax_geo;ax.set_axis_off();ax.set_xlim(-.1,1.1);ax.set_ylim(-.6,.9)
        ax.plot([0,1],[0,0],color='#777',lw=2);ax.scatter([0,.3,1],[0,0,0],s=[90,65,65],color=['#333',COLORS['near'],COLORS['far']],zorder=3)
        ax.text(0,.3,'Mirror',ha='center');ax.text(.3,.3,f'Near AI\nD = {cfg.near:g} m',ha='center',color=COLORS['near']);ax.text(1,.3,f'Far AI\nD = {cfg.far:g} m',ha='center',color=COLORS['far']);ax.text(.65,-.42,f'Baseline L = {cfg.baseline:g} m   (schematic, not to scale)',ha='center')
        # Display pulse centres at 0, T, 2T; only free intervals are compressed.
        max_width=max(p.duration for group in pulses.values() for p in group)
        spacing=1.65*max_width*1e6
        xall=[]; incident=[]; reflected=[]; sall={'far':[],'near':[]}; oall={'far':[],'near':[]}
        for j in range(3):
            u=np.linspace(-.65*max_width,.65*max_width,500)
            x=u*1e6+j*spacing;xall.extend(x)
            refp=pulses['far'][j]
            if cfg.pulse_shape == 'Square':
                incident.extend((np.abs(u+refp.delay/2) <= refp.command_width/2).astype(float))
                reflected.extend((np.abs(u-refp.delay/2) <= refp.command_width/2).astype(float))
            else:
                incident.extend(np.exp(-.5*((u+refp.delay/2)/refp.sigma)**2))
                reflected.extend(np.exp(-.5*((u-refp.delay/2)/refp.sigma)**2))
            for name in ('near','far'):
                p=pulses[name][j];oall[name].extend(p.omega(p.center+u)/max(p.peak_input,1e-30));sall[name].extend(sensitivity(p.center+u,pulses[name]))
            if j<2:
                xgap=np.linspace(x[-1],(j+1)*spacing-.65*max_width*1e6,40)[1:-1];xall.extend(xgap)
                incident.extend(np.zeros(len(xgap)));reflected.extend(np.zeros(len(xgap)))
                for name in ('near','far'):
                    oall[name].extend(np.zeros(len(xgap)));sall[name].extend(np.full(len(xgap),1 if j==0 else -1))
        self.ax_pulse.plot(xall,incident,color='#888888',lw=.8,label='Far incident intensity')
        self.ax_pulse.plot(xall,reflected,color='#aaaaaa',lw=.9,ls='--',label='Far reflected intensity')
        for name in ('near','far'):
            self.ax_pulse.plot(xall,oall[name],color=COLORS[name],lw=1.4,label=f'{name.capitalize()} AI')
            self.ax_s.plot(xall,sall[name],color=COLORS[name],lw=1.4,label=f'{name.capitalize()} AI')
        for ax in (self.ax_pulse,self.ax_s):ax.set_xticks([0,spacing,2*spacing],['0','T','2T']);ax.set_xlabel('Pulse centres (free intervals compressed)');ax.grid(alpha=.2);ax.legend(frameon=False,fontsize=8)
        self.ax_pulse.set_title('Input intensities and effective Rabi envelopes');self.ax_pulse.set_ylabel('Normalized intensity / Rabi rate')
        self.ax_s.set_title('Selected-path sensitivity to optical phase');self.ax_s.set_ylabel('Sensitivity')
        for name in ('near','far','diff'):
            label={'far':'Far AI / 2δkD_far','near':'Near AI / 2δkD_near','diff':'(Far − near) / 2δkL'}[name]
            self.ax_low.semilogy(flo,np.maximum(abs(low[name])**2,1e-24),color=COLORS[name],lw=1.4,label=label)
            self.ax_high.loglog(fhi,np.maximum(high[name],1e-24),color=COLORS[name],lw=1.4,label=label)
            if sims is not None:
                self.ax_low.semilogy(sims['flo'],np.maximum(abs(sims['low'][name])**2,1e-24),'o',mfc='none',mec=COLORS[name],ms=2.5,lw=0)
                self.ax_high.loglog(sims['fhi'],np.maximum(sims['high_power'][name],1e-24),'o',mfc='none',mec=COLORS[name],ms=2.5,lw=0)
        # Instantaneous pi/2-pi-pi/2 single-AI reference. The 1/T window
        # covers one complete period of 16 sin^4(pi f T), whose mean is 6.
        ideal_low=16*np.sin(np.pi*flo*cfg.T)**4
        self.ax_low.semilogy(flo,np.maximum(ideal_low,1e-24),color='#333333',ls='--',lw=1.2,label='Ideal instantaneous AI')
        self.ax_high.loglog(fhi,np.full_like(fhi,6.0),color='#333333',ls='--',lw=1.2,label='Ideal instantaneous AI')
        self.ax_low.set(title='Frequency response: exact',xlabel='Frequency (Hz)',ylabel=r'Normalized $|H|^2$')
        self.ax_high.set(title=f'Frequency response: {1/cfg.T:g} Hz local mean',xlabel='Frequency (Hz)',ylabel=r'Mean normalized $|H|^2$')
        for ax in (self.ax_low,self.ax_high):ax.grid(True,which='both',alpha=.2);ax.legend(frameon=False,fontsize=7)
        def db(value):
            value=np.asarray(value)
            return 10*np.log10(np.maximum(value,1e-30))
        self.ax_mirror.semilogx(flo,db(mirror_low),color='#0072B2',lw=1.1,label='Theory: exact (low frequency)')
        self.ax_mirror.semilogx(fhi,db(mirror_high),color='#D55E00',lw=1.3,label=f'Theory: {1/cfg.T:g} Hz window power ratio')
        delay_reference=4*np.sin(np.pi*fhi*cfg.baseline/C)**2
        self.ax_mirror.semilogx(fhi,db(delay_reference),color='#777',lw=1,ls='--',label='Identical responses: delay only (exact)')
        if sims is not None:
            self.ax_mirror.semilogx(sims['flo'],db(sims['mirror_low']),'o',mfc='none',mec='#0072B2',ms=2.5,lw=0,label='Time simulation: exact')
            self.ax_mirror.semilogx(sims['fhi'],db(sims['mirror_high']),'o',mfc='none',mec='#D55E00',ms=2.5,lw=0,label='Time simulation: window ratio')
        self.ax_mirror.set(title='Mirror displacement: common-mode residual / single-AI reference',xlabel='Frequency (Hz)',ylabel='Residual ratio (dB)')
        self.ax_mirror.grid(True,which='both',alpha=.2);self.ax_mirror.legend(frameon=False,fontsize=7,ncol=2)
        far=pulses['far'];near=pulses['near']
        stats=[]
        for name,ps in (('Far',far),('Near',near)):
            pp=[np.sin(p.area/2)**2 for p in ps[:2]]
            amp=.5*np.sin(ps[0].area)**2*np.sin(ps[1].area/2)**2
            stats.append(f'{name}: P_split={pp[0]:.3f}, P_mirror={pp[1]:.3f}, path amplitude={amp:.3f}')
        mode='Theory + time simulation (open circles)' if sims is not None else 'Theory only'
        self.info.set(mode+'\nInput widths: '+f'{far[0].command_width*1e6:.3f} / {far[1].command_width*1e6:.3f} µs\n'+'\n'.join(stats)+'\nSingle AIs: 2 δkD; difference: 2 δkL. Gaussian envelopes use ±6σ.\nMirror: selected paths only.' + ('\nNear AI normalization undefined at D_near = 0.' if cfg.near == 0 else ''))
        self.canvas.draw_idle()
    def export(self):
        if self.result is None:messagebox.showinfo('Export','Calculate a result first.');return
        target=filedialog.asksaveasfilename(defaultextension='.png',filetypes=[('PNG image','*.png'),('PDF figure','*.pdf'),('SVG figure','*.svg')])
        if not target:return
        try:
            p=Path(target);self.fig.savefig(p,dpi=250)
            cfg,pulses,flo,low,fhi,high,sims,mirror_low,mirror_high=self.result
            with p.with_suffix('.csv').open('w',newline='',encoding='utf-8-sig') as stream:
                w=csv.writer(stream);w.writerow(['series','frequency_hz','far_power','near_power','difference_power','ideal_instantaneous_power'])
                for j,f in enumerate(flo):w.writerow(['theory_exact',f,*[abs(low[k][j])**2 for k in ('far','near','diff')],16*np.sin(np.pi*f*cfg.T)**4])
                for j,f in enumerate(fhi):w.writerow(['theory_local_mean',f,*[high[k][j] for k in ('far','near','diff')],6.0])
                if sims:
                    for j,f in enumerate(sims['flo']):w.writerow(['simulation_exact',f,*[abs(sims['low'][k][j])**2 for k in ('far','near','diff')],16*np.sin(np.pi*f*cfg.T)**4])
                    for j,f in enumerate(sims['fhi']):w.writerow(['simulation_local_mean',f,*[sims['high_power'][k][j] for k in ('far','near','diff')],6.0])
            mirror_path=p.with_name(p.stem+'_mirror_rejection.csv')
            with mirror_path.open('w',newline='',encoding='utf-8-sig') as stream:
                w=csv.writer(stream);w.writerow(['series','frequency_hz','residual_power_ratio','residual_db'])
                for label,freq,values in (('theory_exact',flo,mirror_low),('theory_window_ratio',fhi,mirror_high)):
                    for f,v in zip(freq,values):w.writerow([label,f,v,10*np.log10(v) if np.isfinite(v) and v>0 else ''])
                if sims:
                    for label,freq,values in (('simulation_exact',sims['flo'],sims['mirror_low']),('simulation_window_ratio',sims['fhi'],sims['mirror_high'])):
                        for f,v in zip(freq,values):w.writerow([label,f,v,10*np.log10(v) if np.isfinite(v) and v>0 else ''])
            self.info.set(f'Exported {p.name}, response CSV and mirror rejection CSV.')
        except Exception as e:messagebox.showerror('Export error',str(e))

if __name__=='__main__':
    root=tk.Tk();App(root);root.mainloop()



