import os
import csv, glob, statistics as st, json
c=299792458
def load(f):
    rows=[r for r in csv.reader(open(f)) if r and not r[0].startswith(('#','time'))]
    return [float(r[0]) for r in rows],[float(r[2]) for r in rows]
def cross(t,v,i0,level,up=True):
    for i in range(i0,len(v)-1):
        if (v[i]<level<=v[i+1]) if up else (v[i]>=level>v[i+1]):
            return t[i]+(level-v[i])/(v[i+1]-v[i])*(t[i+1]-t[i])
runs=[("d24in_small_avg16",0.6096,"small","24 in"),("d290in_medium_avg16",7.366,"medium","290 in"),("wall9p455m_avg16",9.455,"medium","9.455 m wall")]
out=[]
for p,d,ap,lab in runs:
    m={"r50":[],"pk":[],"fwc":[],"fw":[],"amp":[]}; traces=[]
    for f1 in sorted(glob.glob(f"{p}_*_ch1.csv")):
        t,a=load(f1); _,b=load(f1.replace("_ch1","_ch2"))
        ba=st.median(a[:1800]); bb=st.median(b)
        ib=max(range(len(b)),key=lambda i:b[i]); pb=b[ib]-bb
        tl=cross(t,[x-bb for x in b],ib-30,0.5*pb)
        aa=[x-ba for x in a]
        ia=max(range(ib,len(a)),key=lambda i:a[i]); pa=aa[ia]
        r=cross(t,aa,ib,0.5*pa); fdn=cross(t,aa,ia,0.5*pa,up=False)
        m["r50"].append((r-tl)*1e9); m["pk"].append((t[ia]-tl)*1e9)
        m["fwc"].append(((r+fdn)/2-tl)*1e9); m["fw"].append((fdn-r)*1e9); m["amp"].append(pa)
        traces.append([((t[i]-tl)*1e9, aa[i]/pa) for i in range(ib-30,ib+200)])
    # average normalized trace on a 10 ns grid relative to laser edge (nearest sample)
    grid=list(range(-200,1801,10)); avg=[]
    for g in grid:
        vals=[min(tr,key=lambda q:abs(q[0]-g))[1] for tr in traces]
        avg.append(round(st.mean(vals),4))
    res={k:(st.mean(v),st.stdev(v)/len(v)**.5) for k,v in m.items()}
    out.append(dict(label=lab,dist=d,aperture=ap,metrics=res,grid=grid,trace=avg))
    print(lab, {k:f"{v[0]:.1f}±{v[1]:.1f}" for k,v in res.items()})
def fit(xs,ys):
    n=len(xs);mx=sum(xs)/n;my=sum(ys)/n
    s=sum((x-mx)*(y-my) for x,y in zip(xs,ys))/sum((x-mx)**2 for x in xs);return s,my-s*mx
for k in ("r50","pk","fwc"):
    xs=[o["dist"] for o in out]; ys=[o["metrics"][k][0] for o in out]
    s,b=fit(xs,ys); s2,_=fit(xs[1:],ys[1:])
    print(f"{k}: slope all {s:.2f} ns/m, medium pair {s2:.2f} ns/m (expect 6.67)")
json.dump(out,open(os.path.join(os.path.dirname(os.path.abspath(__file__)),"cal.json"),"w"))
