"""English desktop interface for the Bragg temperature model."""
import csv
import json
import threading
import traceback
from dataclasses import asdict, fields
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import numpy as np
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
from bragg_model import Parameters, calculate, pulse_duration, calibrate_ensemble_pulses

PARAMS = [
 ('Atom / cloud', [('ground_F','Ground hyperfine state F','choice'),('temperature_uK','Transverse temperature (µK)','float'),('temperature_sigma_uK','Temperature Allan deviation (µK)','float'),('longitudinal_nK','Longitudinal temperature (nK)','float'),('initial_sigma_mm','Initial 1D RMS cloud size (mm)','float'),('flight_ms','Flight to middle pulse (ms)','float'),('separation_ms','Pulse-centre separation T (ms)','float')]),
 ('Optics', [('waist_mm','Intensity 1/e² waist (mm)','float'),('offset_x_mm','Cloud centre offset X (mm)','float'),('offset_y_mm','Cloud centre offset Y (mm)','float'),('incident_mW','Incident peak power (mW)','float'),('reflected_mW','Reflected peak power (mW)','float'),('detuning_GHz',"Blue detuning from F → F′=2 (GHz)",'float'),('two_photon_detuning_kHz','Two-photon detuning (kHz)','float')]),
 ('Pulses / readout', [('pulse_shape','Power envelope','choice'),('pulse1_us','Auto π/2 power FWHM (µs)','float'),('pulse2_us','Auto π power FWHM (µs)','float'),('pulse3_us','Auto π/2 power FWHM (µs)','float'),('measured_A','Measured peak-to-peak A','float')]),
 ('Scan / numerics', [('scan_min_uK','Scan minimum (µK)','float'),('scan_max_uK','Scan maximum (µK)','float'),('scan_points','Scan points','int'),('derivative_step_uK','Central difference step (µK)','float'),('samples','Sobol samples','int'),('integration_steps','Pulse integration steps','int'),('seed','Sobol seed','int')])]

class App(tk.Tk):
 def __init__(self):
    super().__init__(); self.title('Bragg Temperature Response — Rb-87'); self.geometry('1500x930'); self.minsize(1000,700)
    self.vars={}; self.result=None; self.p=None; self.calibration=None
    root=ttk.Panedwindow(self,orient='horizontal'); root.pack(fill='both',expand=True)
    left=ttk.Frame(root,width=440); root.add(left,weight=0)
    right=ttk.Frame(root); root.add(right,weight=1)
    canvas=tk.Canvas(left,highlightthickness=0,width=445); bar=ttk.Scrollbar(left,orient='vertical',command=canvas.yview)
    canvas.configure(yscrollcommand=bar.set); bar.pack(side='right',fill='y'); canvas.pack(side='left',fill='both',expand=True)
    form=ttk.Frame(canvas,padding=8); window=canvas.create_window((0,0),window=form,anchor='nw')
    form.bind('<Configure>',lambda e:canvas.configure(scrollregion=canvas.bbox('all')))
    canvas.bind('<Configure>',lambda e:canvas.itemconfigure(window,width=e.width))
    defaults=Parameters()
    for heading,items in PARAMS:
      box=ttk.LabelFrame(form,text=heading,padding=6); box.pack(fill='x',pady=4); box.columnconfigure(1,weight=1)
      for row,(key,label,kind) in enumerate(items):
        ttk.Label(box,text=label).grid(row=row,column=0,sticky='w',pady=2)
        v=tk.StringVar(value=str(getattr(defaults,key))); self.vars[key]=v
        if key=='ground_F': widget=ttk.Combobox(box,textvariable=v,values=('1','2'),state='readonly',width=13)
        elif key=='pulse_shape': widget=ttk.Combobox(box,textvariable=v,values=('Blackman','Square'),state='readonly',width=13)
        else: widget=ttk.Entry(box,textvariable=v,width=15, state='readonly' if key in ('pulse1_us','pulse2_us','pulse3_us') else 'normal')
        widget.grid(row=row,column=1,sticky='ew',padx=(6,0),pady=2)
    ttk.Label(form, text='Pulse widths are calibrated on Calculate using the reference cloud. π/2 uses half the fitted π width.', wraplength=405).pack(fill='x',pady=3)
    for key in ('pulse1_us','pulse2_us','pulse3_us'): self.vars[key].set('After Calculate')
    for key, variable in self.vars.items():
      if key not in ('pulse1_us','pulse2_us','pulse3_us'): variable.trace_add('write', self.invalidate_pulse_display)
    actions=ttk.Frame(form); actions.pack(fill='x',pady=8)
    self.run_button=ttk.Button(actions,text='Calculate',command=self.start); self.run_button.pack(side='left',expand=True,fill='x')
    self.save_button=ttk.Button(actions,text='Export results',command=self.export,state='disabled'); self.save_button.pack(side='left',expand=True,fill='x',padx=5)
    ttk.Button(actions,text='Reset',command=self.reset).pack(side='left')
    self.status=tk.StringVar(value='Ready. Set inputs and click Calculate.'); ttk.Label(form,textvariable=self.status,wraplength=400).pack(fill='x')
    self.progress=ttk.Progressbar(form,maximum=100); self.progress.pack(fill='x',pady=5)
    self.figure=Figure(figsize=(10,7),dpi=100,layout='constrained'); self.axes=self.figure.subplots(2,2)
    self.plot=FigureCanvasTkAgg(self.figure,master=right)
    toolbar=NavigationToolbar2Tk(self.plot,right,pack_toolbar=False); toolbar.update()
    # The result panel uses labelled cards instead of a dense text block.
    self.summary_text='Two-state Bragg model. Calculate to see results.'
    result_panel=ttk.Frame(right,padding=(8,4,8,8)); result_panel.pack(side='bottom',fill='x')
    header=ttk.Frame(result_panel); header.pack(fill='x',pady=(0,4))
    ttk.Label(header,text='CALCULATION RESULTS',font=('Segoe UI',10,'bold')).pack(side='left')
    ttk.Button(header,text='Details & assumptions',command=self.show_details).pack(side='right')
    self.result_note=tk.StringVar(value='Results appear after calculation.')
    ttk.Label(header,textvariable=self.result_note,foreground='#667085').pack(side='right',padx=12)
    grid=ttk.Frame(result_panel); grid.pack(fill='x')
    self.result_values={}; self.card_titles=[]; self.card_values=[]
    cards=[('rabi','Peak two-photon Rabi frequency'),('pi_fwhm','Cloud-averaged π pulse FWHM'),
           ('half_fwhm','π/2 pulse FWHM'),('transfer_pi','Mean π-pulse transfer'),
           ('transfer_half','Mean π/2-pulse transfer'),('offset','+ℏk output offset P₀'),
           ('slope','Temperature response dP₀/dT⊥'),('model_a','Model contrast A'),
           ('measured_a','Measured contrast A'),('phase','Equivalent phase Allan deviation'),
           ('support','π/2 / π pulse support'),('reference','Reference conditions')]
    for col in range(4): grid.columnconfigure(col,weight=1,uniform='result')
    for index,(key,title) in enumerate(cards):
      card=tk.Frame(grid,background='#f7f9fc',highlightbackground='#d4dce7',highlightthickness=1,padx=8,pady=5)
      card.grid(row=index//4,column=index%4,sticky='nsew',padx=2,pady=2)
      title_label=tk.Label(card,text=title,background='#f7f9fc',foreground='#526277',font=('Segoe UI',9),anchor='w',justify='left',wraplength=200)
      title_label.pack(fill='x',anchor='w'); self.card_titles.append(title_label)
      value=tk.StringVar(value='—'); self.result_values[key]=value
      value_label=tk.Label(card,textvariable=value,background='#f7f9fc',foreground='#006ba4' if key=='phase' else '#17283d',font=('Segoe UI',12,'bold'),anchor='w',justify='left',wraplength=200)
      value_label.pack(fill='x',anchor='w'); self.card_values.append(value_label)
    def resize_cards(event):
      wrap=max(75,int(event.width/4)-24)
      for label in self.card_titles+self.card_values: label.configure(wraplength=wrap)
    grid.bind('<Configure>',resize_cards)
    toolbar.pack(side='bottom',fill='x')
    self.plot.get_tk_widget().pack(side='top',fill='both',expand=True)

 def show_details(self):
    window=tk.Toplevel(self); window.title('Calculation details and assumptions'); window.geometry('900x500')
    frame=ttk.Frame(window,padding=10); frame.pack(fill='both',expand=True)
    scroll=ttk.Scrollbar(frame); scroll.pack(side='right',fill='y')
    text=tk.Text(frame,wrap='word',font=('Consolas',10),yscrollcommand=scroll.set,padx=8,pady=8)
    text.pack(fill='both',expand=True); scroll.config(command=text.yview)
    text.insert('1.0',self.summary_text); text.config(state='disabled')
 def get_params(self):
    d={}
    for _,items in PARAMS:
      for key,_,kind in items:
        if key in ('pulse1_us','pulse2_us','pulse3_us'):
          d[key]=getattr(Parameters(),key); continue
        v=self.vars[key].get().strip()
        try: d[key]=int(v) if kind=='int' or key=='ground_F' else float(v) if kind=='float' else v
        except ValueError: raise ValueError(f'Invalid value for {key}: {v}')
    p=Parameters(**d); p.validate(); return p
 def invalidate_pulse_display(self, *_):
    for key in ('pulse1_us','pulse2_us','pulse3_us'): self.vars[key].set('Recalculate')
 def reset(self):
    for key,value in asdict(Parameters()).items():
      if key not in ('pulse1_us','pulse2_us','pulse3_us'): self.vars[key].set(str(value))
    self.invalidate_pulse_display()
 def start(self):
    try: p=self.get_params()
    except Exception as exc: messagebox.showerror('Invalid parameters',str(exc)); return
    self.p=p; self.result=None; self.run_button.config(state='disabled'); self.save_button.config(state='disabled'); self.progress['value']=0
    self.status.set('Calibrating the cloud-averaged π pulse, then calculating…')
    def worker():
      try:
        effective, calibration = calibrate_ensemble_pulses(p,lambda v:self.after(0,lambda:self.progress.configure(value=100*v)))
        r=calculate(effective,lambda v:self.after(0,lambda:self.progress.configure(value=30+70*v)))
        self.after(0,lambda:self.done(r,effective,calibration))
      except Exception:
        err=traceback.format_exc(); self.after(0,lambda:self.failed(err))
    threading.Thread(target=worker,daemon=True).start()
 def failed(self,error):
    self.run_button.config(state='normal'); self.status.set('Calculation failed.'); messagebox.showerror('Calculation error',error)
 def done(self,r,effective,calibration):
    self.result=r; self.p=effective; self.calibration=calibration; p=self.p;
    for key in ('pulse1_us','pulse2_us','pulse3_us'): self.vars[key].set(f'{getattr(p,key):.6f}')
    self.run_button.config(state='normal'); self.save_button.config(state='normal'); self.progress['value']=100
    self.status.set('Complete. Export saves the results of this run, even if inputs are subsequently edited.')
    a,b,c,d=self.axes.flatten()
    for ax in (a,b,c,d): ax.clear(); ax.grid(alpha=.25)
    a.plot(r['temperatures'],r['single'],color='#006ba4'); a.scatter([p.temperature_uK],[r['single_ref']],color='black',s=22); a.set(xlabel='Transverse temperature (µK)',ylabel='Transfer probability',title='Single π pulse: |−ℏk⟩ → |+ℏk⟩')
    b.plot(r['temperatures'],r['offset'],color='#bc4e25'); b.scatter([p.temperature_uK],[r['offset_ref']],color='black',s=22); b.set(xlabel='Transverse temperature (µK)',ylabel='P₀',title='Three-pulse +ℏk output offset')
    c.plot(r['phase'],r['fringe'],color='#31834c'); c.set(xlabel='Scanned interferometer phase (rad)',ylabel='Output probability',title='+ℏk fringe at reference temperature',xlim=(0,2*np.pi))
    c.set_xticks([0,np.pi/2,np.pi,3*np.pi/2,2*np.pi],['0','π/2','π','3π/2','2π'])
    d.plot(r['temperatures'],4*np.abs(r['coherences']),label='Model A (peak-to-peak)'); d.axhline(p.measured_A,color='#bc4e25',ls='--',label='User A for phase conversion'); d.set(xlabel='Transverse temperature (µK)',ylabel='A',title='Fringe amplitude comparison'); d.legend()
    self.plot.draw()
    terms='; '.join(f"F′={f}: {v/(2*np.pi*1000):.4f} kHz" for f,v in r['terms'].items())
    txt=(f"REFERENCE RESULTS   F={p.ground_F}, T⊥={p.temperature_uK:g} µK; shape={p.pulse_shape}\n"
         f"Peak two-photon Ωeff/2π = {r['omega']/(2*np.pi*1000):.5f} kHz  |  contributions: {terms}\n"
         f"Incident/reflected centre intensity = {r['I1']:.3f} / {r['I2']:.3f} W/m²\n"
         f"Ensemble π FWHM = {calibration['fwhm_pi_us']:.4f} µs; π/2 FWHM = {calibration['fwhm_pi_over_2_us']:.4f} µs (half π width)\n"
         f"Ensemble transfer at π = {calibration['pi_average_transfer']:.5f}; at π/2 width = {calibration['pi_over_2_average_transfer']:.5f} (not necessarily 0.5)\n"
         f"Single-pulse transfer = {r['single_ref']:.6f}  |  three-pulse +ℏk output P₀ = {r['offset_ref']:.6f}\n"
         f"dP₀/dT⊥ = {r['slope']:+.6f} per µK  |  model A = {r['model_A']:.6f}  |  supplied A = {p.measured_A:.6f}\n"
         f"Equivalent phase Allan deviation = {r['phase_noise_mrad']:.3f} mrad  (|dP₀/dT| × σT / (A/2))\n"
         f"Pulse support lengths (µs): {', '.join(f'{pulse_duration(p.pulse_shape,w):.2f}' for w in (p.pulse1_us,p.pulse2_us,p.pulse3_us))}\n"
         "Model: two momentum states; D2 excited states adiabatically eliminated; ΔmF=0; correlated ballistic sampling. "
         "Two main paths interfere, other paths are incoherent background. No Raman/detection, spontaneous emission, higher orders or wave-packet separation. Compare Ωeff with the ~30 kHz next-order separation at 780 nm; strong coupling challenges the two-state approximation. "
         "The offset-derived phase is a fixed-offset mid-fringe equivalent, not necessarily a true phase shift. Check Sobol/step convergence.")
    self.summary_text=txt
    values={
      'rabi':f"{r['omega']/(2*np.pi*1000):.3f} kHz",
      'pi_fwhm':f"{calibration['fwhm_pi_us']:.3f} µs",
      'half_fwhm':f"{calibration['fwhm_pi_over_2_us']:.3f} µs",
      'transfer_pi':f"{calibration['pi_average_transfer']*100:.2f} %",
      'transfer_half':f"{calibration['pi_over_2_average_transfer']*100:.2f} %",
      'offset':f"{r['offset_ref']:.5f}",
      'slope':f"{r['slope']:+.5f} / µK",
      'model_a':f"{r['model_A']:.4f}",
      'measured_a':f"{p.measured_A:.4f}",
      'phase':f"{r['phase_noise_mrad']:.2f} mrad",
      'support':f"{pulse_duration(p.pulse_shape,p.pulse1_us):.2f} / {pulse_duration(p.pulse_shape,p.pulse2_us):.2f} µs",
      'reference':f"F={p.ground_F}  ·  {p.temperature_uK:g} µK  ·  {p.pulse_shape}"}
    for key,value in values.items(): self.result_values[key].set(value)
    self.result_note.set('Last completed calculation')
 def export(self):
    if self.result is None: return
    folder=filedialog.askdirectory(title='Select output folder')
    if not folder: return
    try:
      folder=Path(folder); r=self.result; p=self.p
      with (folder/'temperature_scan.csv').open('w',newline='',encoding='utf-8-sig') as f:
        wr=csv.writer(f); wr.writerow(['temperature_uK','single_pulse_transfer','three_pulse_offset','model_peak_to_peak_A'])
        wr.writerows(zip(r['temperatures'],r['single'],r['offset'],4*np.abs(r['coherences'])))
      with (folder/'fringe.csv').open('w',newline='',encoding='utf-8-sig') as f:
        wr=csv.writer(f); wr.writerow(['phase_rad','probability']); wr.writerows(zip(r['phase'],r['fringe']))
      out={'inputs':asdict(p),'pulse_calibration':self.calibration,'results':{'three_pulse_output_port':'+ħk','fringe_phase_convention':'plus-port principal-path coherence; phase origin is model-defined','peak_omega_eff_rad_s':r['omega'],'hyperfine_terms_rad_s':r['terms'],'single_pulse_transfer':r['single_ref'],'three_pulse_offset':r['offset_ref'],'temperature_slope_per_uK':r['slope'],'model_peak_to_peak_A':r['model_A'],'equivalent_phase_allan_mrad':r['phase_noise_mrad']},'summary':self.summary_text}
      (folder/'results.json').write_text(json.dumps(out,indent=2,ensure_ascii=False),encoding='utf-8')
      self.figure.savefig(folder/'results.png',dpi=200)
      messagebox.showinfo('Export complete',f'Saved CSV, JSON and PNG to:\n{folder}')
    except Exception as exc: messagebox.showerror('Export failed',str(exc))

if __name__=='__main__': App().mainloop()
