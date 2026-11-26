"""Interactive finite-phase fringe recovery. Requires numpy, scipy and matplotlib.

Simulation phase is known only for display. Fits use output probabilities only.
Noise values are standard deviations in probability units; no clipping is used.
"""
from dataclasses import dataclass, replace
from pathlib import Path
import csv
import json
import queue
import threading
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, font as tkfont

import numpy as np
from scipy.optimize import minimize
from scipy.special import ndtr
from numpy.polynomial.legendre import leggauss
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk

TWO_PI = 2 * np.pi
NORMAL_NOISE = 'Gaussian (independent)'
WHITE_NOISE = 'Uniform white (independent)'
FIXED_PHASE = 'Uniform: [-pi, pi] (full period)'
FINITE_PHASE = 'Uniform: custom interval'

@dataclass(frozen=True)
class Settings:
    phase_model: str
    center: float
    width: float
    contrast: float
    offset: float
    noise_model: str
    noise_sd: float
    shots: int
    seed: int

    def validate(self):
        numbers = [self.center, self.width, self.contrast, self.offset, self.noise_sd]
        if not np.all(np.isfinite(numbers)):
            raise ValueError('All numeric values must be finite.')
        if self.phase_model not in (FIXED_PHASE, FINITE_PHASE) or self.noise_model not in (NORMAL_NOISE, WHITE_NOISE):
            raise ValueError('Select a supported phase and noise model.')
        if not 0.05 <= self.width <= TWO_PI:
            raise ValueError('Phase interval width must be between 0.05 and 2π rad.')
        if not 0.01 <= self.contrast <= 0.98 or not 0 < self.offset < 1:
            raise ValueError('Contrast must be 0.01–0.98 and offset must be between 0 and 1.')
        if self.offset - self.contrast/2 < 0 or self.offset + self.contrast/2 > 1:
            raise ValueError('The noiseless fringe must stay within P = 0 to 1.')
        if not 0.001 <= self.noise_sd <= 0.2:
            raise ValueError('Noise standard deviation must be between 0.001 and 0.2.')
        if not 30 <= self.shots <= 20000 or self.seed < 0:
            raise ValueError('Shots must be 30–20000 and seed must be nonnegative.')


def simulate(s):
    s.validate()
    rng = np.random.default_rng(s.seed)
    phase = rng.uniform(s.center - s.width/2, s.center + s.width/2, s.shots)
    if s.noise_model == NORMAL_NOISE:
        noise = rng.normal(0, s.noise_sd, s.shots)
    else:
        noise = rng.uniform(-np.sqrt(3)*s.noise_sd, np.sqrt(3)*s.noise_sd, s.shots)
    probability = s.offset + s.contrast/2*np.sin(phase) + noise
    return phase, probability


# Cached Gauss-Legendre nodes: numerical integration under Gaussian detection noise.
_GL_X, _GL_W = leggauss(256)
def gaussian_density(x, a, b, sigma, mu, width, phase_model, n=256):
    nodes, weights = (_GL_X, _GL_W) if n == 256 else leggauss(n)
    theta, w = mu + width*nodes/2, weights/2
    centers = b + a*np.sin(theta)
    z = (np.asarray(x)[:, None] - centers[None, :])/sigma
    return np.sum(np.exp(-.5*z*z)*w, axis=1)/(sigma*np.sqrt(2*np.pi))


def interval_mass(lo, hi, mu, width, model):
    """Exact probability in phase intervals [lo, hi], including wraps."""
    lo, hi = np.asarray(lo), np.asarray(hi)
    ans = np.zeros_like(lo, dtype=float)
    for k in range(-5, 6):
        l, h = lo + TWO_PI*k, hi + TWO_PI*k
        ans += np.maximum(0., np.minimum(h, mu+width/2) - np.maximum(l, mu-width/2))/width
    return ans


def uniform_noise_density(x, a, b, sigma, mu, width, model):
    # If e is uniform on [-sqrt(3)*sigma, +sqrt(3)*sigma],
    # Shift phase by pi/2, then integrate the equivalent cosine interval.
    h = np.sqrt(3)*sigma
    low = np.clip((np.asarray(x)-h-b)/a, -1., 1.)
    high = np.clip((np.asarray(x)+h-b)/a, -1., 1.)
    angle_lo, angle_hi = np.arccos(high), np.arccos(low)
    cosine_center = mu - np.pi/2
    mass = interval_mass(angle_lo, angle_hi, cosine_center, width, model)
    mass += interval_mass(TWO_PI-angle_hi, TWO_PI-angle_lo, cosine_center, width, model)
    return np.maximum(mass/(2*h), 0.)


def density(x, p, phase_model, noise_model):
    a, b, sigma, mu, width = p
    mu = (mu + np.pi) % TWO_PI - np.pi
    if noise_model == NORMAL_NOISE:
        return gaussian_density(x, a, b, sigma, mu, width, phase_model)
    return uniform_noise_density(x, a, b, sigma, mu, width, phase_model)


def fit_probabilities(x, phase_model, noise_model, seed=0, starts=7):
    """Fit marginalized likelihood. Never uses generated phase or true parameters."""
    x = np.asarray(x, dtype=float)
    if not np.all(np.isfinite(x)) or len(x) < 30:
        raise ValueError('At least 30 finite probability observations are required.')
    rng = np.random.default_rng(seed + 341)
    q02, q98 = np.quantile(x, [.02, .98])
    amp0 = np.clip((q98-q02)/2, .03, .42)
    b0 = np.clip((q98+q02)/2, .05, .95)
    phase_width_bounds = (.05, TWO_PI)
    bounds = [(.005, .49), (.01, .99), (.001, .2), (0., np.pi), phase_width_bounds]
    # Physical constraints imposed by parameterization: a <= b <= 1-a.
    # Variables are a, normalized offset, noise, phase center and phase width.
    def unpack(v):
        a, offset_fraction, sigma, mu, width = v
        # The optimizer uses the cosine-equivalent folded branch; convert to sine phase.
        return np.array([a, a + (1-2*a)*offset_fraction, sigma, mu + np.pi/2, width])
    def objective(v):
        p = unpack(v)
        if phase_model == FIXED_PHASE:
            p[3:] = [0., TWO_PI]
        pdf = density(x, p, phase_model, noise_model)
        return -float(np.log(np.maximum(pdf, 1e-300)).sum())
    initial=[]
    for i in range(starts):
        a = float(np.clip(amp0*rng.uniform(.85, 1.45), .01, .47))
        b = float(np.clip(b0+rng.normal(0,.035), a+.001, 1-a-.001))
        fraction = np.clip((b-a)/(1-2*a), .001, .999)
        initial.append([a, fraction, float(rng.uniform(.008,.045)),
                        float(rng.uniform(.15,np.pi-.15)),
                        float(rng.uniform(.65, min(2.5,phase_width_bounds[1])))])
    optbounds=[bounds[0],(.001,.999),*bounds[2:]]
    if phase_model == FIXED_PHASE:
        optbounds[3] = (0., 0.)
        optbounds[4] = (TWO_PI, TWO_PI)
        for start in initial:
            start[3:] = [0., TWO_PI]
    runs=[]
    for start in initial:
        result = minimize(objective, start, method='L-BFGS-B', bounds=optbounds,
                          options={'maxiter': 500, 'ftol': 1e-9, 'maxls': 30})
        if np.isfinite(result.fun):
            runs.append(result)
    if not runs:
        raise RuntimeError('All likelihood fits failed.')
    good = [r for r in runs if r.success]
    best = min(good or runs, key=lambda r:r.fun)
    parameters = unpack(best.x)
    if phase_model == FIXED_PHASE:
        parameters[3:] = [0., TWO_PI]
    return {'parameters': parameters, 'nll': float(best.fun), 'success': bool(best.success),
            'message': str(best.message), 'successful_starts': len(good), 'starts': starts,
            'alternative_best_nll': float(min(r.fun for r in runs))}


def parametric_bootstrap(s, fit, replicates, report_progress=lambda i, n: None):
    """Refit independent samples generated from the fitted model; returns successful fits."""
    a, b, sigma, mu, width = fit['parameters']
    generating = replace(s, contrast=float(2*a), offset=float(b), noise_sd=float(sigma),
                         center=float(mu), width=float(width))
    samples = []
    for i in range(replicates):
        report_progress(i + 1, replicates)
        sim_settings = replace(generating, seed=s.seed + 10001 + i)
        try:
            _, sample = simulate(sim_settings)
            result = fit_probabilities(sample, s.phase_model, s.noise_model,
                                       seed=s.seed + 20001 + i, starts=2)
            if result['success']:
                values = result['parameters'].copy()
                # Unwrap equivalent sine branches near the original fitted centre.
                delta1 = (values[3] - mu + np.pi) % TWO_PI - np.pi
                delta2 = (np.pi - values[3] - mu + np.pi) % TWO_PI - np.pi
                values[3] = mu + (delta1 if abs(delta1) < abs(delta2) else delta2)
                samples.append(values)
        except (ValueError, RuntimeError, FloatingPointError):
            continue
    return np.asarray(samples, dtype=float).reshape(-1, 5)


def descriptive_ks(x, parameters, noise_model):
    """Plug-in empirical CDF distance; no fitted-parameter p-value is implied."""
    a, b, sigma, mu, width = parameters
    nodes, weights = leggauss(512)
    means = b + a*np.sin(mu + width*nodes/2)
    ordered = np.sort(x)
    z = ordered[:, None] - means[None, :]
    if noise_model == NORMAL_NOISE:
        cdf = np.sum(ndtr(z/sigma)*(weights/2), axis=1)
    else:
        half_range = np.sqrt(3)*sigma
        cdf = np.sum(np.clip((z+half_range)/(2*half_range), 0, 1)*(weights/2), axis=1)
    n = len(ordered)
    return float(max(np.max(np.arange(1,n+1)/n-cdf),
                     np.max(cdf-np.arange(n)/n)))


class FringeApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title('Finite-Phase Fringe Simulator and Fit')
        self.geometry('1400x800'); self.minsize(1050, 650)
        try:
            self.state('zoomed')  # Windows: fit the available desktop, including DPI scaling.
        except tk.TclError:
            pass
        self.configure_fonts()
        self.result = None
        self.messages = queue.Queue()
        self.values = {}
        self.build()
        self.after(150, self.check_queue)

    def configure_fonts(self):
        for name in ('TkDefaultFont', 'TkTextFont', 'TkMenuFont', 'TkHeadingFont'):
            tkfont.nametofont(name).configure(size=11)
        tkfont.nametofont('TkHeadingFont').configure(weight='bold')
        style = ttk.Style(self)
        style.configure('Treeview', font=('Segoe UI', 11), rowheight=29)
        style.configure('Treeview.Heading', font=('Segoe UI', 11, 'bold'))

    def build(self):
        self.columnconfigure(1, weight=1); self.rowconfigure(0, weight=1)
        side=ttk.Frame(self, padding=12); side.grid(row=0,column=0,sticky='ns')
        right=ttk.Frame(self,padding=(0,12,12,12)); right.grid(row=0,column=1,sticky='nsew')
        right.columnconfigure(0,weight=1); right.rowconfigure(2,weight=1)
        ttk.Label(side,text='Simulation settings',font=('Segoe UI',14,'bold')).grid(row=0,column=0,columnspan=2,sticky='w',pady=(0,10))
        fields=[('Phase model','phase_model',FIXED_PHASE,[FIXED_PHASE,FINITE_PHASE]),
                ('Phase centre (rad)','center','0',None),
                ('Phase width (rad)','width','6.283185307179586',None),
                ('Contrast, peak to peak','contrast','0.242',None),
                ('Probability offset','offset','0.3015',None),
                ('Noise model','noise_model',NORMAL_NOISE,[NORMAL_NOISE,WHITE_NOISE]),
                ('Noise std. dev.','noise_sd','0.0145',None),
                ('Number of shots','shots','600',None),('Random seed','seed','20261126',None),
                ('Bootstrap replicates','bootstrap','20',None)]
        self.entries = {}
        for row,(label,key,default,options) in enumerate(fields,1):
            ttk.Label(side,text=label).grid(row=row,column=0,sticky='w',pady=4)
            var=tk.StringVar(value=default); self.values[key]=var
            if options: widget=ttk.Combobox(side,textvariable=var,values=options,state='readonly',width=22)
            else: widget=ttk.Entry(side,textvariable=var,width=25)
            widget.grid(row=row,column=1,sticky='ew',padx=(10,0),pady=4)
            self.entries[key] = widget
        self.entries['phase_model'].bind('<<ComboboxSelected>>', self.update_phase_fields)
        self.update_phase_fields()
        explanation=('Phase is uniform in the selected interval.\nWidth is the total interval length in radians.\nFixed interval: [-π, π], width 2π.\nNoise is independent per shot; its value is SD.\nAll probabilities use 0–1 units; no clipping.')
        ttk.Label(side,text=explanation,justify='left',wraplength=350).grid(row=11,column=0,columnspan=2,sticky='w',pady=(10,12))
        self.run_button=ttk.Button(side,text='Simulate and fit',command=self.run_analysis)
        self.run_button.grid(row=12,column=0,columnspan=2,sticky='ew',pady=3)
        self.export_button=ttk.Button(side,text='Export results...',command=self.export,state='disabled')
        self.export_button.grid(row=13,column=0,columnspan=2,sticky='ew',pady=3)
        model_frame = ttk.LabelFrame(side, text='Current model', padding=10)
        model_frame.grid(row=14,column=0,columnspan=2,sticky='ew',pady=(15,0))
        self.model_description = tk.StringVar()
        ttk.Label(model_frame,textvariable=self.model_description,justify='left',wraplength=370).grid(row=0,column=0,sticky='w')
        for key in ('phase_model','center','width','noise_model'):
            self.values[key].trace_add('write', self.update_model_description)
        self.update_model_description()
        result_frame=ttk.Frame(right)
        result_frame.grid(row=0,column=0,sticky='ew',pady=(0,5)); result_frame.columnconfigure(0,weight=1)
        ttk.Label(result_frame,text='Input vs fitted',font=('Segoe UI',12,'bold')).grid(row=0,column=0,sticky='w',pady=(0,4))
        self.table=ttk.Treeview(result_frame,columns=('input','fit','uncertainty','error'),show='tree headings',height=5)
        for key,title,w in [('#0','Parameter',150),('input','Input',120),('fit','Fitted',120),('uncertainty','Bootstrap SD',150),('error','Relative error',140)]:
            self.table.heading(key,text=title);self.table.column(key,width=w,anchor='w' if key=='#0' else 'e',stretch=True)
        self.table.grid(row=1,column=0,sticky='ew')
        self.status=tk.StringVar(value='Ready. The fit uses output probabilities only.')
        ttk.Label(right,textvariable=self.status,justify='left',wraplength=1150).grid(row=1,column=0,sticky='ew',pady=5)
        self.figure=Figure(figsize=(11,4.5),dpi=100,constrained_layout=True)
        self.figure.set_facecolor('white')
        self.ax_fringe=self.figure.add_subplot(121); self.ax_density=self.figure.add_subplot(122)
        self.ax_fringe.set(xlabel='Unwrapped phase (rad)',ylabel='Output probability',title='Simulated fringe')
        self.ax_density.set(xlabel='Output probability',ylabel='Probability density',title='Output distribution')
        self.canvas=FigureCanvasTkAgg(self.figure,master=right); self.canvas.get_tk_widget().grid(row=2,column=0,sticky='nsew')
        toolbar_frame=ttk.Frame(right);toolbar_frame.grid(row=3,column=0,sticky='ew')
        NavigationToolbar2Tk(self.canvas,toolbar_frame).update();self.canvas.draw()

    def update_model_description(self, *args):
        if self.values['phase_model'].get() == FIXED_PHASE:
            phase = 'Phase: uniform on [−π, π] (full period)'
            fit = 'Fit: contrast, offset and noise SD'
        else:
            centre = self.values['center'].get().strip() or '?'
            width = self.values['width'].get().strip() or '?'
            phase = f'Phase: uniform; centre = {centre} rad, width = {width} rad'
            fit = 'Fit: contrast, offset, noise SD, phase centre and width'
        if self.values['noise_model'].get() == NORMAL_NOISE:
            noise = 'Noise: independent Gaussian, SD = σ'
        else:
            noise = 'Noise: independent uniform on [−√3σ, +√3σ]'
        self.model_description.set(f'P = P₀ + (C / 2) sin(φ) + ε\n{phase}\n{noise}\n{fit}')

    def update_phase_fields(self, event=None):
        fixed = self.values['phase_model'].get() == FIXED_PHASE
        if fixed:
            self.values['center'].set('0')
            self.values['width'].set(str(TWO_PI))
        for key in ('center', 'width'):
            self.entries[key].configure(state='disabled' if fixed else 'normal')

    def read_settings(self):
        v={k:var.get() for k,var in self.values.items()}
        # In the fixed option these values are set and locked by the GUI.
        return Settings(v['phase_model'],float(v['center']),float(v['width']),float(v['contrast']),float(v['offset']),v['noise_model'],float(v['noise_sd']),int(v['shots']),int(v['seed']))

    def run_analysis(self):
        try:
            s=self.read_settings();s.validate()
            replicates=int(self.values['bootstrap'].get())
            if not 10 <= replicates <= 200:
                raise ValueError('Bootstrap replicates must be between 10 and 200.')
        except (ValueError,OverflowError) as exc:
            messagebox.showerror('Invalid input',str(exc));return
        self.run_button.config(state='disabled');self.export_button.config(state='disabled')
        self.status.set('Simulating and fitting multiple starting points...')
        def task():
            try:
                phase,x=simulate(s);fit=fit_probabilities(x,s.phase_model,s.noise_model,s.seed)
                if s.noise_model == NORMAL_NOISE:
                    a,b,sigma,mu,width=fit['parameters']
                    p256=gaussian_density(x,a,b,sigma,mu,width,s.phase_model,256)
                    p512=gaussian_density(x,a,b,sigma,mu,width,s.phase_model,512)
                    fit['quadrature_loglike_difference_512_minus_256']=float(np.log(np.maximum(p512,1e-300)).sum()-np.log(np.maximum(p256,1e-300)).sum())
                fit['ks_distance'] = descriptive_ks(x, fit['parameters'], s.noise_model)
                samples = parametric_bootstrap(s, fit, replicates,
                    lambda i,n: self.messages.put(('progress', f'Bootstrap refits: {i}/{n}')))
                fit['bootstrap_requested'] = replicates
                fit['bootstrap_samples'] = samples.tolist()
                fit['bootstrap_successful'] = len(samples)
                self.messages.put(('ok',(s,phase,x,fit)))
            except Exception as exc:
                self.messages.put(('error',str(exc)))
        threading.Thread(target=task,daemon=True).start()

    def check_queue(self):
        try:
            while True:
                kind,payload=self.messages.get_nowait()
                if kind=='progress':
                    self.status.set(payload); continue
                self.run_button.config(state='normal')
                if kind=='error':
                    self.status.set('Analysis failed.');messagebox.showerror('Analysis failed',payload)
                else:
                    self.result=payload;self.draw_result(*payload);self.export_button.config(state='normal')
        except queue.Empty:
            pass
        self.after(150,self.check_queue)

    def draw_result(self,s,phase,x,fit):
        a,b,sigma,mu,width=fit['parameters'];self.ax_fringe.clear();self.ax_density.clear()
        start=min(np.min(phase),s.center-np.pi);end=max(np.max(phase),s.center+np.pi)
        grid=np.linspace(start,end,1000)
        self.ax_fringe.scatter(phase,x,s=10,alpha=.32,color='#497e9b',edgecolors='none',label='Simulated shots')
        self.ax_fringe.plot(grid,s.offset+s.contrast/2*np.sin(grid),color='#b64f38',lw=2,label='True fringe')
        self.ax_fringe.plot(grid,b+a*np.sin(grid),color='#153e58',lw=2,ls='--',label='Fitted fringe')
        self.ax_fringe.set(xlabel='True unwrapped phase (rad)',ylabel='Output probability',title='Simulated shots and reconstructed fringe');self.ax_fringe.legend(loc='best',fontsize=8)
        margin=max(.03,4*max(s.noise_sd,sigma));xx=np.linspace(min(x.min(),b-a,s.offset-s.contrast/2)-margin,max(x.max(),b+a,s.offset+s.contrast/2)+margin,500)
        truep=np.array([s.contrast/2,s.offset,s.noise_sd,s.center,s.width])
        self.ax_density.hist(x,bins='fd',density=True,color='#96b8c7',edgecolor='white',alpha=.75,label='Simulated observations')
        self.ax_density.plot(xx,density(xx,truep,s.phase_model,s.noise_model),color='#b64f38',lw=2,label='True model density')
        self.ax_density.plot(xx,density(xx,fit['parameters'],s.phase_model,s.noise_model),color='#153e58',lw=2,ls='--',label='Fitted model density')
        self.ax_density.set(xlabel='Output probability',ylabel='Probability density',title='Probability distribution');self.ax_density.legend(loc='best',fontsize=8)
        for ax in (self.ax_fringe,self.ax_density): ax.spines[['top','right']].set_visible(False)
        for ax in (self.ax_fringe,self.ax_density):
            ax.title.set_fontsize(13)
            ax.xaxis.label.set_size(12); ax.yaxis.label.set_size(12)
            ax.tick_params(axis='both', labelsize=10)
            legend = ax.get_legend()
            if legend:
                for text in legend.get_texts(): text.set_fontsize(10)
        self.canvas.draw_idle()
        for item in self.table.get_children(): self.table.delete(item)
        raw=np.asarray(fit.get('bootstrap_samples', []),dtype=float).reshape(-1,5)
        sd=np.std(raw,axis=0,ddof=1) if len(raw)>=2 else np.full(5,np.nan)
        sd[0] *= 2
        rows=[('Contrast',s.contrast,2*a,sd[0]),('Offset',s.offset,b,sd[1]),
              ('Noise SD',s.noise_sd,sigma,sd[2]),('Phase centre*',s.center,mu,sd[3]),
              ('Phase width',s.width,width,sd[4])]
        for label,truth,estimate,uncertainty in rows:
            fixed=s.phase_model==FIXED_PHASE and label in ('Phase centre*','Phase width')
            fit_text='N/A' if fixed and label=='Phase centre*' else (f'{estimate:.5f} (fixed)' if fixed else f'{estimate:.5f}')
            sd_text='N/A' if fixed or len(raw)<10 else f'{uncertainty:.5f}'
            relative='N/A' if fixed or label=='Phase centre*' or abs(truth)<1e-12 else f'{abs(estimate-truth)/abs(truth)*100:.2f}%'
            self.table.insert('', 'end',text=label,values=(f'{truth:.5f}',fit_text,sd_text,relative))
        warning='' if fit['success'] else ' Warning: optimizer did not converge.'
        if fit['successful_starts']<2: warning+=' Few successful starts; results may be unstable.'
        if abs(fit.get('quadrature_loglike_difference_512_minus_256',0))>.1: warning+=' Quadrature is inaccurate; use a larger noise SD or refine integration.'
        if fit['alternative_best_nll'] < fit['nll']-0.1: warning+=' A nonconverged start had a better likelihood.'
        phase_note = 'Full-period phase centre is not identifiable.' if s.phase_model == FIXED_PHASE else '*Phase centre shown on sine-symmetric [π/2, 3π/2] branch.'
        self.status.set(f"Fit starts converged: {fit['successful_starts']}/{fit['starts']} | Bootstrap: {fit.get('bootstrap_successful',0)}/{fit.get('bootstrap_requested',0)} refits | Empirical CDF distance D = {fit.get('ks_distance',float('nan')):.4f} (descriptive, no p-value).{warning}\nBootstrap SD is conditional on the fitted model; fewer than 10 successful refits: N/A. Relative error = |fit − input| / |input|. {phase_note}")

    def export(self):
        if self.result is None:return
        folder=filedialog.askdirectory(title='Choose an output folder')
        if not folder:return
        try:
            s,phase,x,fit=self.result;path=Path(folder)
            with (path/'simulated_shots.csv').open('w',encoding='utf-8',newline='') as f:
                w=csv.writer(f);w.writerow(['shot','true_phase_rad','output_probability']);w.writerows(zip(range(1,len(x)+1),phase,x))
            from dataclasses import asdict
            fit_json={**fit,'parameters':fit['parameters'].tolist()}
            (path/'fit_results.json').write_text(json.dumps({'settings':asdict(s),'fit_parameter_order':['half_contrast','offset','noise_sd','phase_center_rad','phase_width_rad'],'fit':fit_json},indent=2),encoding='utf-8')
            with (path/'bootstrap_samples.csv').open('w',encoding='utf-8',newline='') as f:
                w=csv.writer(f); w.writerow(['half_contrast','offset','noise_sd','phase_center_rad','phase_width_rad']); w.writerows(fit.get('bootstrap_samples',[]))
            self.figure.savefig(path/'simulation_and_fit.png',dpi=200)
            messagebox.showinfo('Export complete',f'Files saved in:\n{folder}')
        except Exception as exc: messagebox.showerror('Export failed',str(exc))

if __name__ == '__main__':
    FringeApp().mainloop()
