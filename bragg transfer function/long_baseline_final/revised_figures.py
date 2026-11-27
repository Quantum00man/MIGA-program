"""Plot three-pulse overlaps and dimensionless atomic phase power transfer."""
from pathlib import Path
import csv
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from make_figures import (HERE, SHAPES, WIDTHS, DIST, C_LIGHT, T, params, build_schedule,
                          save, atom_phase_transfer_function)
from bragg_transfer_function_propagation_ui import sensitivity_function

def sequence_overlaps():
    for distance in DIST:
        fig, axes=plt.subplots(2,3,figsize=(7.2,4.5),sharex=True,sharey=True)
        fig.subplots_adjust(left=.10,right=.98,bottom=.24,top=.91,wspace=.17,hspace=.28)
        delay=2*distance/C_LIGHT
        for row,shape in enumerate(SHAPES):
            for col in range(3):
                ax=axes[row,col]; width=WIDTHS[1 if col==1 else 0]
                time=np.linspace(-90e-6,110e-6,4001)
                if shape=='Square':
                    inc=(np.abs(time)<=width/2).astype(float)
                    ret=(np.abs(time-delay)<=width/2).astype(float)
                else:
                    sigma=width/(2*np.sqrt(2*np.log(2)))
                    inc=np.exp(-time**2/(2*sigma**2))*(np.abs(time)<=6*sigma)
                    ret=np.exp(-(time-delay)**2/(2*sigma**2))*(np.abs(time-delay)<=6*sigma)
                effective=np.sqrt(inc*ret)
                ax.plot(time*1e6,inc,color='#777777',lw=1)
                ax.plot(time*1e6,ret,color='#999999',ls='--',lw=1)
                ax.plot(time*1e6,effective,color='#0072B2',lw=1.7)
                ax.set(xlim=(-85,105),ylim=(-.04,1.10))
                ax.set_title(f'{shape} · pulse {col+1} · {width*1e6:.0f} µs',pad=7)
                ax.text(.02,.93,chr(ord('a')+3*row+col),transform=ax.transAxes,va='top',fontweight='bold')
                if col==0: ax.set_ylabel('Normalized amplitude')
        fig.supxlabel('Time relative to each incident pulse center (µs)',y=.12,fontsize=9)
        fig.legend(handles=[Line2D([0],[0],color='#777',label='Incident intensity'),
                           Line2D([0],[0],color='#999',ls='--',label='Reflected intensity'),
                           Line2D([0],[0],color='#0072B2',lw=1.7,label='Effective Rabi envelope')],
                   loc='lower center',bbox_to_anchor=(.5,.025),ncol=3,frameon=False)
        save(fig, f'04_three_pulses_L_{distance:g}m')

def transfer_samples(frequency, p, pulse_list):
    """Integrate smooth pulse Fourier factors on a 5 Hz grid, with exact phase factors.

    5 Hz spacing resolves the Fourier envelope of a sub-millisecond pulse. The
    rapid free-evolution fringes are evaluated directly at each requested point.
    """
    anchors=np.arange(0,100000+5,5.0)
    omega=2*np.pi*frequency
    ga=2*np.pi*anchors
    result=np.zeros(len(frequency),complex)
    for pulse in pulse_list:
        order=max(256,int(np.ceil(20*1e5*pulse.duration))+64)
        x,w=np.polynomial.legendre.leggauss(order)
        u=x*pulse.duration/2
        g=sensitivity_function(pulse.effective_center+u,p,pulse_list)
        weights=w*pulse.duration/2*g
        values=np.empty(len(anchors),complex)
        for start in range(0,len(anchors),512):
            block=ga[start:start+512]
            values[start:start+512]=np.exp(-1j*block[:,None]*u[None,:])@weights
        local=np.interp(frequency,anchors,values.real)+1j*np.interp(frequency,anchors,values.imag)
        result+=local*np.exp(-1j*omega*pulse.effective_center)
    for a,b in ((pulse_list[0].end,pulse_list[1].start),(pulse_list[1].end,pulse_list[2].start)):
        s=float(sensitivity_function(np.array([(a+b)/2]),p,pulse_list)[0])
        d=b-a
        result+=s*d*np.exp(-1j*omega*(a+d/2))*np.sinc(frequency*d)
    return p.bragg_order*1j*omega*result

def squared_transfer(export_plots=True):
    # Eight points per 4-Hz fringe above 10 Hz; log spacing resolves low f.
    frequency=np.unique(np.r_[np.geomspace(.1,10,1500), np.arange(10.0,100000.01,.5)])
    fig,axes=plt.subplots(2,3,figsize=(7.2,4.6),sharex=True,sharey=True)
    fig.subplots_adjust(left=.105,right=.98,bottom=.17,top=.91,wspace=.15,hspace=.30)
    high_curves={}
    data_dir=HERE/'data' if (HERE/'data').is_dir() else HERE
    with (data_dir/'atomic_transfer_squared_data.csv').open('w',newline='',encoding='utf-8') as f:
        writer=csv.writer(f); writer.writerow(['shape','distance_m','frequency_Hz','H_AI_squared'])
        for row,shape in enumerate(SHAPES):
            for col,d in enumerate(DIST):
                p=params(shape,d); pulses=build_schedule(p)
                h=transfer_samples(frequency,p,pulses)
                # Compare the accelerated integration with the original routine.
                probes=np.geomspace(.11,99000,160)
                direct=atom_phase_transfer_function(probes,p,pulses)
                approx=transfer_samples(probes,p,pulses)
                scale=max(np.max(np.abs(direct)),1e-12)
                err=np.max(np.abs(direct-approx))/scale
                assert err < 2e-5, (shape,d,err)
                print(shape,d,'max absolute discrepancy / peak:',err,'max sampled |H|²:',np.max(abs(h)**2),flush=True)
                y=np.abs(h)**2
                linear=frequency>=10
                sampled_f=frequency[linear]
                sampled_y=y[linear]
                high_curves[(shape,d)]=(sampled_f[3:-4]+.25,
                    np.convolve(sampled_y, np.ones(8)/8, mode='valid'))
                ax=axes[row,col]
                ax.loglog(frequency,y,color='#0072B2' if shape=='Square' else '#D55E00',lw=.6,rasterized=True)
                ax.axhline(16,color='#777',ls=':',lw=.75)
                ax.set_ylim(1e-12,1e4); ax.set_xlim(.1,1e5)
                ax.set_title(f'{shape} · L = {d:g} m',pad=7)
                ax.text(.03,.94,chr(ord('a')+row*3+col),transform=ax.transAxes,va='top',fontweight='bold')
                if col==0: ax.set_ylabel('Atomic phase transfer |H|²')
                if row==1: ax.set_xlabel('Fourier frequency (Hz)')
                writer.writerows((shape,d,format(x,'.8g'),format(z,'.12g')) for x,z in zip(frequency,y))
    if not export_plots:
        plt.close(fig)
        return
    save(fig,'05_atomic_phase_transfer_squared')
    fig,axes=plt.subplots(1,3,figsize=(7.2,3.1),sharex=True,sharey=True)
    fig.subplots_adjust(left=.105,right=.98,bottom=.27,top=.87,wspace=.17)
    for col,d in enumerate(DIST):
        ax=axes[col]
        for shape,color in zip(SHAPES,('#0072B2','#D55E00')):
            x,y=high_curves[(shape,d)]
            # Log-spaced display samples of the 4-Hz local power average.
            fx=np.geomspace(100,99990,1000)
            power=np.interp(fx,x,y)
            power=np.where(power>=1e-10,power,np.nan)
            ax.loglog(fx,power,color=color,lw=1.4,label=shape)
        ax.set(xlim=(100,1e5),ylim=(1e-10,1e2),xlabel='Fourier frequency (Hz)')
        ax.set_title(f'L = {d:g} m',pad=7)
        ax.text(0,1.04,chr(ord('a')+col),transform=ax.transAxes,va='bottom',fontweight='bold')
        if col==0: ax.set_ylabel('Local mean of |H|²')
    fig.legend(handles=[Line2D([0],[0],color=c,lw=1.4,label=s) for s,c in zip(SHAPES,('#0072B2','#D55E00'))],
               loc='lower center',bbox_to_anchor=(.5,.015),ncol=2,frameon=False)
    save(fig,'06_high_frequency_comparison')

if __name__=='__main__':
    sequence_overlaps()
    squared_transfer()
