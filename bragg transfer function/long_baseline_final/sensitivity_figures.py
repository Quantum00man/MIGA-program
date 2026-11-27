"""Fixed-input sensitivity functions for the three final distances."""
import csv
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from make_figures import HERE, DIST, SHAPES, params, build_schedule, save
from bragg_transfer_function_propagation_ui import sensitivity_function

COLORS={'Square':'#0072B2','Gaussian':'#D55E00'}
STYLES={'Square':'-','Gaussian':'--'}

def full_time_grid(pulses):
    parts=[np.array([pulses[0].start-100e-6])]
    for j,pulse in enumerate(pulses):
        parts.append(np.linspace(pulse.start,pulse.end,401))
        if j<2:
            parts.append(np.array([(pulse.end+pulses[j+1].start)/2]))
    parts.append(np.array([pulses[-1].end+100e-6]))
    return np.unique(np.concatenate(parts))

def create():
    fig,axes=plt.subplots(2,2,figsize=(7.2,5.3))
    fig.subplots_adjust(left=.105,right=.98,bottom=.17,top=.91,wspace=.28,hspace=.45)
    rows=[]
    for idx,d in enumerate(DIST):
        ax=axes.flat[idx]
        for shape in SHAPES:
            p=params(shape,d); pulses=build_schedule(p)
            t=full_time_grid(pulses)
            s=sensitivity_function(t,p,pulses)
            ax.plot(t*1e3,s,color=COLORS[shape],ls=STYLES[shape],lw=1.35)
            rows.extend((shape,d,'full',f'{x:.12g}',f'{y:.12g}') for x,y in zip(t,s))
        ax.set_xlim(-5,505); ax.set_ylim(-2.25,1.6)
        ax.set_xticks([0,250,500],['0','T','2T'])
        ax.set_xlabel('Time (T = 250 ms)')
        ax.set_ylabel('Phase-normalized sensitivity s(t)')
        ax.set_title(f'L = {d:g} m',pad=8)
        ax.axhline(0,color='#aaaaaa',lw=.55,zorder=0)
        ax.text(0,1.045,chr(ord('a')+idx),transform=ax.transAxes,va='bottom',fontweight='bold')
    ax=axes.flat[3]
    t_rel=np.linspace(-150e-6,170e-6,1601)
    for shape in SHAPES:
        p=params(shape,3000); pulses=build_schedule(p)
        t=t_rel+p.center_separation
        s=sensitivity_function(t,p,pulses)
        ax.plot(t_rel*1e6,s,color=COLORS[shape],ls=STYLES[shape],lw=1.35)
        rows.extend((shape,3000,'middle_zoom',f'{x:.12g}',f'{y:.12g}') for x,y in zip(t,s))
    ax.set_xlim(-150,170); ax.set_ylim(-2.25,1.6)
    ax.set_xlabel('Time relative to T (µs)')
    ax.set_ylabel('Phase-normalized sensitivity s(t)')
    ax.set_title('L = 3000 m: middle pulse',pad=8)
    ax.axhline(0,color='#aaaaaa',lw=.55,zorder=0)
    ax.text(0,1.045,'d',transform=ax.transAxes,va='bottom',fontweight='bold')
    fig.legend(handles=[Line2D([0],[0],color=COLORS[s],ls=STYLES[s],lw=1.4,label=s) for s in SHAPES],
               loc='lower center',bbox_to_anchor=(.5,.01),ncol=2,frameon=False)
    save(fig,'04_sensitivity_function')
    with (HERE/'data'/'sensitivity_function_data.csv').open('w',newline='',encoding='utf-8') as f:
        w=csv.writer(f);w.writerow(['shape','distance_m','view','time_from_first_input_center_s','sensitivity']);w.writerows(rows)

if __name__=='__main__':
    create()
