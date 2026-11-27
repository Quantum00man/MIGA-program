"""Independently calibrate the splitter width at each atom-reflector distance."""
from pathlib import Path
import csv
import sys
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'probability_ratio_study'))
from make_probability_ratio_figures import overlap_area_per_peak, C_LIGHT, params
sys.path.insert(0,str(Path.home()/'.codex/skills/nature-figure/scripts'))
from audit_panel_alignment import require_matplotlib_panel_alignment

plt.rcParams.update({'font.family':'sans-serif','font.sans-serif':['DejaVu Sans'],
 'font.size':9,'axes.labelsize':9,'axes.titlesize':9,'xtick.labelsize':8,
 'ytick.labelsize':8,'legend.fontsize':8,'pdf.fonttype':42,'svg.fonttype':'none',
 'axes.spines.top':False,'axes.spines.right':False})

DIST=(150.,1000.,3000.,10000.)
SHAPES=('Square','Gaussian')
COLORS={'Square':'#0072B2','Gaussian':'#D55E00'}
MIRROR_WIDTH=60e-6

def area(shape,distance,width,omega):
    return omega*overlap_area_per_peak(shape,np.asarray(width,dtype=float),distance)

def splitter_width_for_probability(shape,distance,omega,target):
    """Find the first positive-area match; reject the zero-transfer case."""
    if not (0<target<=.5):
        return None
    target_area=2*np.arcsin(np.sqrt(target))
    left=1e-9
    right=300e-6
    assert area(shape,distance,np.array([right]),omega)[0]>target_area
    for _ in range(70):
        mid=(left+right)/2
        if area(shape,distance,np.array([mid]),omega)[0]<target_area:
            left=mid
        else:
            right=mid
    return (left+right)/2

def main():
    fig,axes=plt.subplots(4,2,figsize=(7.2,8.5),sharex=True,sharey=True)
    fig.subplots_adjust(left=.105,right=.98,bottom=.115,top=.965,wspace=.17,hspace=.43)
    width=np.linspace(15e-6,70e-6,1401)
    summaries=[];samples=[]
    for row,d in enumerate(DIST):
        for col,shape in enumerate(SHAPES):
            ax=axes[row,col]
            omega=params(shape,0).omega_pi_over_2
            theta_s=area(shape,d,width,omega)
            probability_s=np.sin(theta_s/2)**2
            theta_m=area(shape,d,np.array([MIRROR_WIDTH]),omega)[0]
            probability_m=float(np.sin(theta_m/2)**2)
            target=probability_m/2
            match=splitter_width_for_probability(shape,d,omega,target)
            if shape=='Square' and 2*d/C_LIGHT*1e6>15:
                ax.axvspan(15,min(70,2*d/C_LIGHT*1e6),color='#eeeeee',zorder=0)
            ax.plot(width*1e6,probability_s,color=COLORS[shape],lw=1.7)
            ax.vlines(30,0,.70,color='#999999',lw=.8,ls=':')
            ax.axhline(target,color='#555555',lw=1,ls='--')
            if match is not None:
                actual=float(np.sin(area(shape,d,np.array([match]),omega)[0]/2)**2)
                assert abs(actual-target)<1e-11
                ax.plot(match*1e6,target,'o',ms=4.3,mfc='white',mec=COLORS[shape],mew=1.2)
                annotation=f'Mirror: {100*probability_m:.2f}%\nMatch: {match*1e6:.2f} µs'
                status='matched'
            else:
                annotation='60 µs mirror: no overlap\nNo nonzero 1:2 match'
                status='no_mirror_overlap'
            label_x=.12 if shape=='Square' and d==3000 else .035
            ax.text(label_x,.94,annotation,transform=ax.transAxes,va='top',fontsize=8)
            ax.text(0,1.04,chr(ord('a')+2*row+col),transform=ax.transAxes,va='bottom',fontweight='bold')
            ax.set_title(f'{shape}  |  L = {d:g} m',pad=7)
            ax.set(xlim=(15,70),ylim=(-.025,1.05))
            ax.set_yticks([0,.5,1]);
            if col==0: ax.set_ylabel('Transition probability')
            if row==3: ax.set_xlabel('Splitter input width / FWHM (µs)')
            summaries.append((shape,d,2*d/C_LIGHT*1e6,omega/(2*np.pi*1000),probability_m,target,
                              '' if match is None else match*1e6,status))
            samples.extend((shape,d,float(w*1e6),float(v),target) for w,v in zip(width,probability_s))
    handles=[Line2D([0],[0],color='#333',lw=1.6,label='Splitter probability'),
             Line2D([0],[0],color='#555',lw=1,ls='--',label='Half mirror probability'),
             Line2D([0],[0],marker='o',mfc='white',mec='#333',color='none',label='1:2 match'),
             Line2D([0],[0],color='#999',ls=':',label='Original width: 30 µs'),
             Patch(facecolor='#eeeeee',label='No splitter overlap')]
    fig.legend(handles=handles,loc='lower center',bbox_to_anchor=(.5,.01),ncol=3,frameon=False)
    fig.canvas.draw()
    require_matplotlib_panel_alignment(fig,json_out=HERE/'width_matching.alignment.json',
                                      tolerance_pt=1.5,gutter_tolerance_pt=1.5,strict=True)
    fig.savefig(HERE/'01_splitter_width_matching.pdf',dpi=600)
    fig.savefig(HERE/'01_splitter_width_matching.svg')
    fig.savefig(HERE/'01_splitter_width_matching.png',dpi=300)
    plt.close(fig)
    with (HERE/'width_matching_values.csv').open('w',newline='',encoding='utf-8') as f:
        w=csv.writer(f);w.writerow(['shape','distance_m','roundtrip_delay_us','input_rabi_peak_kHz','mirror_probability','target_splitter_probability','matched_splitter_width_us','status']);w.writerows(summaries)
    with (HERE/'width_matching_curves.csv').open('w',newline='',encoding='utf-8') as f:
        w=csv.writer(f);w.writerow(['shape','distance_m','splitter_width_us','splitter_probability','half_mirror_probability']);w.writerows(samples)
    for line in summaries: print(line)

if __name__=='__main__':
    main()
