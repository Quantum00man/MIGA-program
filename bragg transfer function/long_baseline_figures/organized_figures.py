"""Reorganize the previously computed fixed-input Bragg results."""
import csv
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from make_figures import HERE, DIST, SHAPES, C_LIGHT, save, params, build_schedule, atom_phase_transfer_function

COLORS={'Square':'#0072B2','Gaussian':'#D55E00'}

def refined_low_frequency(shape, distance):
    """Resolve each physical minimum without forcing its value or position."""
    p=params(shape,distance)
    pulses=build_schedule(p)
    def evaluate(x):
        return np.abs(atom_phase_transfer_function(np.asarray(x),p,pulses))**2
    coarse=np.linspace(.1,20,2501)
    power=evaluate(coarse)
    minima=np.flatnonzero((power[1:-1]<power[:-2]) & (power[1:-1]<power[2:]))+1
    left=coarse[minima-1].copy()
    right=coarse[minima+1].copy()
    # Repeatedly refine a separate bracket for every detected minimum.
    for _ in range(5):
        grid=left[:,None]+(right-left)[:,None]*np.linspace(0,1,17)
        values=evaluate(grid.ravel()).reshape(grid.shape)
        ix=np.argmin(values,axis=1)
        row=np.arange(len(ix))
        left=grid[row,np.maximum(ix-1,0)]
        right=grid[row,np.minimum(ix+1,16)]
    center=(left+right)/2
    offsets=np.geomspace(1e-7,.015,36)
    focus=np.r_[center,(center[:,None]+offsets).ravel(),(center[:,None]-offsets).ravel()]
    focus=focus[(focus>=.1)&(focus<=20)]
    x=np.unique(np.r_[coarse,focus])
    y=evaluate(x)
    print(f'{shape}, L={distance:g} m: refined {len(center)} minima; {len(x)} samples',flush=True)
    return x,y

def pulse_sequence():
    # The local widths are kept to scale; the long free intervals are compressed.
    fig,axes=plt.subplots(3,2,figsize=(7.2,6.7),sharex=True,sharey=True)
    fig.subplots_adjust(left=.10,right=.98,bottom=.14,top=.96,wspace=.15,hspace=.37)
    spacing=180.0  # displayed microseconds; not the actual center separation
    local=np.linspace(-85,105,3501) * 1e-6
    for row,d in enumerate(DIST):
        delay=2*d/C_LIGHT
        for col,shape in enumerate(SHAPES):
            ax=axes[row,col]
            for j,width_us in enumerate((30,60,30)):
                width=width_us*1e-6
                if shape=='Square':
                    inc=(abs(local)<=width/2).astype(float)
                    ref=(abs(local-delay)<=width/2).astype(float)
                else:
                    sigma=width/(2*np.sqrt(2*np.log(2)))
                    inc=np.exp(-local**2/(2*sigma**2))*(abs(local)<=6*sigma)
                    ref=np.exp(-(local-delay)**2/(2*sigma**2))*(abs(local-delay)<=6*sigma)
                eff=np.sqrt(inc*ref)
                xx=local*1e6+j*spacing
                # Plot only a local window around each pulse. The gaps are symbolic.
                ax.plot(xx,inc,color='#777777',lw=.9)
                ax.plot(xx,ref,color='#a0a0a0',lw=.9,ls='--')
                ax.plot(xx,eff,color=COLORS[shape],lw=1.45)
            ax.set_xlim(-85,465); ax.set_ylim(-.06,1.12)
            ax.set_title(f'{shape}  |  L = {d:g} m',pad=7)
            ax.text(.02,.92,chr(ord('a')+2*row+col),transform=ax.transAxes,va='top',fontweight='bold')
            ax.set_xticks([0,spacing,2*spacing],['0','T','2T'])
            if col==0: ax.set_ylabel('Normalized amplitude')
            if row==2: ax.set_xlabel('Pulse center (free intervals compressed)')
    fig.legend(handles=[Line2D([0],[0],color='#777',label='Incident intensity'),
                        Line2D([0],[0],color='#a0a0a0',ls='--',label='Reflected intensity'),
                        Line2D([0],[0],color=COLORS['Square'],lw=1.45,label='Square Rabi envelope'),
                        Line2D([0],[0],color=COLORS['Gaussian'],lw=1.45,label='Gaussian Rabi envelope')],
               loc='lower center',bbox_to_anchor=(.5,.015),ncol=2,frameon=False)
    save(fig,'07_complete_three_pulse_sequence')

def transfer():
    curves={}
    input_data=HERE/'atomic_transfer_squared_data.csv'
    if not input_data.exists():
        input_data=HERE/'data'/'atomic_transfer_squared_data.csv'
    with input_data.open(newline='',encoding='utf-8') as f:
        r=csv.DictReader(f)
        for row in r:
            key=(row['shape'],float(row['distance_m']))
            if key not in curves: curves[key]=([],[])
            curves[key][0].append(float(row['frequency_Hz']))
            curves[key][1].append(float(row['H_AI_squared']))
    fig,axes=plt.subplots(2,3,figsize=(7.2,4.8),sharex='row',sharey='row')
    fig.subplots_adjust(left=.105,right=.98,bottom=.18,top=.92,wspace=.17,hspace=.35)
    refined={}
    for col,d in enumerate(DIST):
        for shape in SHAPES:
            f,y=map(np.asarray,curves[(shape,d)])
            assert np.all(np.diff(f)>0)
            fine_f,fine_y=refined_low_frequency(shape,d)
            refined[(shape,d)]=(fine_f,fine_y)
            axes[0,col].loglog(fine_f,fine_y,color=COLORS[shape],lw=1.1,rasterized=True)
            # 8 samples at 0.5 Hz = one 4 Hz free-evolution fringe.
            mask=f>=10
            f_lin=f[mask]; y_lin=y[mask]
            centers=f_lin[3:-4]+.25
            mean=np.convolve(y_lin,np.ones(8)/8,mode='valid')
            freq=np.geomspace(20,99990,1200)
            smooth=np.interp(freq,centers,mean)
            smooth=np.where(smooth>=1e-10,smooth,np.nan)
            axes[1,col].loglog(freq,smooth,color=COLORS[shape],lw=1.35)
        for row in range(2):
            ax=axes[row,col]
            ax.set_ylim(1e-10,1e2)
            ax.text(0,1.05,chr(ord('a')+row*3+col),transform=ax.transAxes,va='bottom',fontweight='bold')
            ax.set_title(f'L = {d:g} m',pad=7)
            if col==0: ax.set_ylabel('|H|²' if row==0 else 'Local mean of |H|²')
            if row==1: ax.set_xlabel('Fourier frequency (Hz)')
        axes[0,col].set_xlim(.1,20)
        axes[1,col].set_xlim(20,1e5)
    fig.legend(handles=[Line2D([0],[0],color=COLORS[s],lw=1.4,label=s) for s in SHAPES],
               loc='lower center',bbox_to_anchor=(.5,.012),ncol=2,frameon=False)
    save(fig,'08_organized_atomic_transfer')
    output_dir=HERE/'data' if (HERE/'data').is_dir() else HERE
    with (output_dir/'atomic_transfer_low_frequency_refined.csv').open('w',newline='',encoding='utf-8') as f:
        w=csv.writer(f); w.writerow(['shape','distance_m','frequency_Hz','H_AI_squared'])
        for (shape,d),(x,y) in refined.items():
            w.writerows((shape,d,format(a,'.12g'),format(b,'.12g')) for a,b in zip(x,y))

if __name__=='__main__':
    pulse_sequence()
    transfer()
