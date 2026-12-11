"""Range a target from averaged captures: python3 range_target.py PREFIX (run in data/)."""
import csv, glob, statistics as st, sys
c=299792458; K=2/c*1e9
IC,SL,OFF=432.71,7.3717,436.8   # FWHM-centre calibration (fit) and fixed-2/c offset
def load(f):
    rows=[r for r in csv.reader(open(f)) if r and not r[0].startswith(('#','time'))]
    return [float(r[0]) for r in rows],[float(r[2]) for r in rows]
def cross(t,v,i0,level,up=True):
    for i in range(i0,len(v)-1):
        if (v[i]<level<=v[i+1]) if up else (v[i]>=level>v[i+1]): return t[i]+(level-v[i])/(v[i+1]-v[i])*(t[i+1]-t[i])
F=[]
for f1 in sorted(glob.glob(f"{sys.argv[1]}_*_ch1.csv")):
    t,a=load(f1); _,b=load(f1.replace("_ch1","_ch2"))
    bb=st.median(b); ib=max(range(len(b)),key=lambda i:b[i]); tl=cross(t,[x-bb for x in b],ib-30,0.5*(b[ib]-bb))
    ba=st.median(a[:1800]); aa=[x-ba for x in a]
    s0=min(range(ib,ib+25),key=lambda i:aa[i]); ia=max(range(s0,s0+300),key=lambda i:aa[i]); pa=aa[ia]
    r=cross(t,aa,s0,0.5*pa); fd=cross(t,aa,ia,0.5*pa,up=False)
    if r is None or fd is None:
        print(f"{f1.split('_')[-2]}: peak {pa*1e3:5.1f} mV  no clean half-maximum crossing, skipped"); continue
    fc=((r+fd)/2-tl)*1e9; F.append(fc)
    print(f"{f1.split('_')[-2]}: peak {pa*1e3:5.1f} mV  FWHM {(fd-r)*1e9:5.0f} ns  peak at {(t[ia]-tl)*1e9:6.0f} ns  centre {fc:6.1f} ns -> {(fc-IC)/SL:6.2f} m fit, {(fc-OFF)/K:6.2f} m 2/c")
m=st.mean(F); md=st.median(F); se=st.stdev(F)/len(F)**.5
print(f"mean {m:.1f} ± {se:.1f} ns (sd {st.stdev(F):.1f}), median {md:.1f} ns")
print(f"range fit: mean {(m-IC)/SL:.2f} ± {se/SL:.2f} m, median {(md-IC)/SL:.2f} m | 2/c: mean {(m-OFF)/K:.2f} m, median {(md-OFF)/K:.2f} m")
