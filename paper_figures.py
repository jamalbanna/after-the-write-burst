#!/usr/bin/env python3
"""Draws the paper's figures into figures.   python3 paper_figures.py"""
import csv, statistics as st
from collections import defaultdict
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
from paper_numbers import D
plt.rcParams.update({"font.family":"Times New Roman","mathtext.fontset":"stix","font.size":8,"axes.titlesize":8,"axes.labelsize":8,
 "xtick.labelsize":7.5,"ytick.labelsize":7.5,"legend.fontsize":7.5,"pdf.fonttype":42,"axes.linewidth":.6,"xtick.major.width":.6,"ytick.major.width":.6,
 "axes.spines.top":False,"axes.spines.right":False})
O,B,K="#d55e00","#0072b2","#555555"
R=[f"r{i}" for i in range(1,6)]
def save(f,n):
    f.savefig(f"figures/{n}.pdf"); f.savefig(f"figures/{n}.png",dpi=220); plt.close(f)

# 1. The three states
f,ax=plt.subplots(figsize=(3.45,1.35)); ax.axis("off"); ax.set_xlim(0,10); ax.set_ylim(0,3.1)
def box(x,y,w,t,c,ink="black"): ax.add_patch(Rectangle((x,y),w,.62,fc=c,ec="black",lw=.6)); ax.text(x+w/2,y+.3,t,ha="center",va="center",color=ink,fontsize=7.5)
for y,n in ((2.3,"Just written"),(1.25,"Rested"),(.2,"Fresh")): ax.text(0,y+.3,n,va="center",fontsize=8)
box(2.0,2.3,1.3,"load","white"); box(3.3,2.3,2.4,"20M updates","#f3c9a8"); box(7.7,2.3,2.25,"reads","#cfe3f1")
box(2.0,1.25,1.3,"load","white"); box(3.3,1.25,2.4,"20M updates","#f3c9a8"); box(5.7,1.25,2.0,"idle","#eeeeee"); box(7.7,1.25,2.25,"reads","#cfe3f1")
box(4.6,.2,3.1,"load final versions","white"); box(7.7,.2,2.25,"reads","#cfe3f1")
ax.annotate("",(7.66,2.6),(5.74,2.6),arrowprops=dict(arrowstyle="->",lw=.6)); ax.text(6.7,2.72,"at once",ha="center",fontsize=7)
f.subplots_adjust(0.01,0.01,.99,.99); save(f,"states")

# 2. Recovery over time
f,axs=plt.subplots(1,4,figsize=(7.1,2.05),sharey=True)
for ax,(e,n) in zip(axs,(("rocksdb-leveled","(a) Leveled"),("rocksdb-readtrig","(b) Leveled, read-triggered"),("rocksdb-universal","(c) Universal"),("wiredtiger","(d) WiredTiger"))):
    for s,l,c,ls in (("just","Just written",O,"-"),("rested","Rested",B,"--"),("fresh","Fresh",K,":")):
        x=defaultdict(list)
        for r in R:
            for q in csv.DictReader(open(f"results/main/{e}__{s}__{r}/samples.csv")):
                if q["phase"]=="read" and q["window"]=="10" and q["metric"]=="scan_mean_us": x[float(q["t"])].append(float(q["value"])/1e3)
        t=sorted(k for k in x if len(x[k])==5)
        ax.plot(t,[st.median(x[k]) for k in t],color=c,ls=ls,lw=1.3,label=l)
        ax.fill_between(t,[min(x[k]) for k in t],[max(x[k]) for k in t],color=c,alpha=.18,lw=0)
    ax.set_yscale("log"); ax.set_ylim(.7,150); ax.set_xlim(0,600); ax.set_xticks([0,200,400,600]); ax.set_title(n,loc="left")
    ax.set_yticks([1,3,10,30,100]); ax.set_yticklabels(["1","3","10","30","100"]); ax.minorticks_off(); ax.grid(axis="y",color="#e4e4e4",lw=.5); ax.set_axisbelow(True)
axs[0].set_ylabel("Mean scan latency (ms)"); f.supxlabel("Seconds since the reads began",fontsize=8,y=.015)
h,l=axs[0].get_legend_handles_labels(); f.legend(h,l,loc="upper center",ncol=3,frameon=False,bbox_to_anchor=(.5,1.02),handlelength=2.6)
f.subplots_adjust(.06,.2,.985,.8,wspace=.16); save(f,"recovery")

# 3. Blocks against latency: each point is one RocksDB run
f,ax=plt.subplots(figsize=(3.45,2.35))
G=(("Leveled (incl. read-triggered)",B,"o",(("main","rocksdb-leveled"),("main","rocksdb-readtrig"),("endure","rocksdb-leveled"))),
   ("Leveled, size ratio 6","#222222","^",(("endure","rocksdb-endure"),)),("Universal",O,"s",(("main","rocksdb-universal"),)))
def nb(v): return v["read_end_cache_miss"]/(v["read_scan_count"]+v["read_get_count"])
for l,c,m,es in G:
    # One read-triggered run compacted during its reads, so it says nothing about rest.
    p=[(D[b,e,"rested",r],D[b,e,"fresh",r]) for b,e in es for r in R if (e,r)!=("rocksdb-readtrig","r3")]
    ax.scatter([100*(nb(a)/nb(z)-1) for a,z in p],[100*(a["read_scan_mean_us"]/z["read_scan_mean_us"]-1) for a,z in p],c=c,marker=m,s=20,label=l,ec="white",lw=.5)
ax.set_xlim(0,120); ax.set_ylim(0,230); ax.set_xlabel("Extra blocks fetched per read, rested vs. fresh (%)"); ax.set_ylabel("Scan slowdown left after rest (%)")
ax.grid(color="#e8e8e8",lw=.5); ax.set_axisbelow(True); ax.legend(frameon=False,loc="upper left",handletextpad=.3)
f.subplots_adjust(.135,.17,.965,.97); save(f,"cause")

# 4. Payoff, using the rule in switch_analysis.py
import sys, io, contextlib
sys.argv=["switch_analysis.py","results/switch"]; ns={}
with contextlib.redirect_stdout(io.StringIO()): exec(compile(open("switch_analysis.py").read(),"switch_analysis.py","exec"),ns)
plt.rcParams.update({"font.size":8,"axes.labelcolor":"black","xtick.color":"black","ytick.color":"black","axes.edgecolor":"black"})
f,axs=plt.subplots(1,2,figsize=(3.45,2.05),sharey=True)
for ax,e,n in ((axs[0],"rocksdb-leveled","(a) Leveled"),(axs[1],"rocksdb-universal","(b) Universal")):
    for s,l,c,ls in (("cleanup","Clean up fully",B,"-"),("switch","Switch to leveled",O,"--")):
        g=ns["diffs"].get((e,s))
        if not g: continue
        n0=min(map(len,g)); t=[i/60 for i in range(n0)]; col=[[d[i]/1e6 for d in g] for i in range(n0)]
        ax.plot(t,[st.median(x) for x in col],color=c,ls=ls,lw=1.3,label=l); ax.fill_between(t,[min(x) for x in col],[max(x) for x in col],color=c,alpha=.18,lw=0)
    ax.axhline(0,color="black",lw=.7); ax.set_xlim(0,30); ax.set_xticks([0,10,20,30]); ax.set_title(n,loc="left"); ax.grid(axis="y",color="#e4e4e4",lw=.5); ax.set_axisbelow(True)
axs[0].set_ylabel("Reads served vs. doing\nnothing (millions)"); axs[1].legend(frameon=False,loc="upper left",handlelength=2.2,borderaxespad=.1)
f.supxlabel("Minutes since the last update",fontsize=8,y=.015); f.subplots_adjust(.155,.2,.97,.9,wspace=.16); save(f,"payoff")
