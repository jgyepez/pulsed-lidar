import json, html, os
c=299792458; K=2/c*1e9
D=json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)),"cal.json")))
RUNC=["var(--s1)","var(--s2)","var(--s3)"]
# ---------- panel A: normalized echoes
W,H,L,R,T,B=640,340,52,20,16,44
x0,x1,y0,y1=-100,1200,-0.15,1.1
X=lambda v:L+(v-x0)/(x1-x0)*(W-L-R); Y=lambda v:T+(y1-v)/(y1-y0)*(H-T-B)
a=[f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="Normalized receiver echoes for the three runs, aligned to the laser edge">']
for v in (0,0.5,1):
    a.append(f'<line class="grid" x1="{L}" x2="{W-R}" y1="{Y(v):.1f}" y2="{Y(v):.1f}"/><text class="tick" x="{L-8}" y="{Y(v)+4:.1f}" text-anchor="end">{v:g}</text>')
for v in range(0,1201,200):
    a.append(f'<text class="tick" x="{X(v):.1f}" y="{H-B+18}" text-anchor="middle">{v}</text>')
a.append(f'<line class="axis" x1="{L}" x2="{W-R}" y1="{Y(0):.1f}" y2="{Y(0):.1f}"/>')
a.append(f'<text class="lab" x="{(L+W-R)/2}" y="{H-6}" text-anchor="middle">time after laser edge (ns)</text>')
a.append(f'<line class="half" x1="{L}" x2="{W-R}" y1="{Y(.5):.1f}" y2="{Y(.5):.1f}"/><text class="tick" x="{W-R}" y="{Y(.5)-6:.1f}" text-anchor="end">half maximum</text>')
for i,d in enumerate(D):
    pts=" ".join(f"{X(g):.1f},{Y(v):.1f}" for g,v in zip(d["grid"],d["trace"]) if x0<=g<=x1)
    a.append(f'<polyline fill="none" stroke="{RUNC[i]}" stroke-width="2" stroke-linejoin="round" points="{pts}"/>')
    fc=d["metrics"]["fwc"][0]
    a.append(f'<line x1="{X(fc):.1f}" x2="{X(fc):.1f}" y1="{Y(.5)-7:.1f}" y2="{Y(.5)+7:.1f}" stroke="{RUNC[i]}" stroke-width="2"/>')
a.append('</svg>')
A="\n".join(a)
# ---------- panel B: FWHM centre vs distance, all three runs equal
xs=[d["dist"] for d in D]; ys=[d["metrics"]["fwc"][0] for d in D]; n=len(xs)
mx=sum(xs)/n; my=sum(ys)/n; Sxx=sum((a-mx)**2 for a in xs)
SL=sum((a-mx)*(b-my) for a,b in zip(xs,ys))/Sxx; IC=my-SL*mx
rs=[b-(IC+SL*a) for a,b in zip(xs,ys)]; SE=(sum(q*q for q in rs)/(n-2))**.5/Sxx**.5
W2,H2=640,340; bx0,bx1=0,10; yy0,yy1=420,520
X2=lambda v:L+(v-bx0)/(bx1-bx0)*(W2-L-R); Y2=lambda v:T+(yy1-v)/(yy1-yy0)*(H2-T-B)
b=[f'<svg viewBox="0 0 {W2} {H2}" role="img" aria-label="FWHM-centre delay against distance for all three runs, with a straight-line fit and the speed-of-light slope">']
for v in range(420,521,20):
    b.append(f'<line class="grid" x1="{L}" x2="{W2-R}" y1="{Y2(v):.1f}" y2="{Y2(v):.1f}"/><text class="tick" x="{L-8}" y="{Y2(v)+4:.1f}" text-anchor="end">{v}</text>')
for v in range(0,11,2):
    b.append(f'<text class="tick" x="{X2(v):.1f}" y="{H2-B+18}" text-anchor="middle">{v}</text>')
b.append(f'<line class="axis" x1="{L}" x2="{W2-R}" y1="{H2-B}" y2="{H2-B}"/>')
b.append(f'<text class="lab" x="{(L+W2-R)/2}" y="{H2-6}" text-anchor="middle">distance from detector front (m)</text>')
cl=lambda x:my+K*(x-mx)
b.append(f'<line x1="{X2(0):.1f}" y1="{Y2(cl(0)):.1f}" x2="{X2(10):.1f}" y2="{Y2(cl(10)):.1f}" stroke="var(--mute)" stroke-width="2" stroke-dasharray="5 4"/>')
b.append(f'<line x1="{X2(0):.1f}" y1="{Y2(IC):.1f}" x2="{X2(10):.1f}" y2="{Y2(IC+SL*10):.1f}" stroke="var(--s7)" stroke-width="2"/>')
b.append(f'<text class="dl" x="{X2(2.2):.1f}" y="{Y2(IC+SL*2.2)+22:.1f}">fit {SL:.2f} ns/m</text>')
b.append(f'<text class="dl" x="{X2(2.2):.1f}" y="{Y2(cl(2.2))-12:.1f}">speed of light 6.67 ns/m</text>')
for d,yv,rv in zip(D,ys,rs):
    x,y=X2(d["dist"]),Y2(yv); tip=html.escape(f'{d["label"]} ({d["aperture"]} aperture): {yv:.1f} ns, {rv:+.2f} ns from the fit')
    b.append(f'<g class="pt" tabindex="0" data-tip="{tip}"><circle cx="{x:.1f}" cy="{y:.1f}" r="14" fill="transparent"/><circle cx="{x:.1f}" cy="{y:.1f}" r="5.5" fill="var(--s7)" stroke="var(--bg)" stroke-width="2"/></g>')
b.append('</svg>')
Bs="\n".join(b)
# table
tr=""
for d in D:
    m=d["metrics"]
    tr+=f'<tr><td>{d["label"]}</td><td>{d["dist"]:.3f}</td><td>{d["aperture"]}</td><td>{m["amp"][0]:.2f}</td><td>{m["r50"][0]:.1f} ± {m["r50"][1]:.1f}</td><td>{m["fwc"][0]:.1f} ± {m["fwc"][1]:.1f}</td><td>{m["fw"][0]:.0f}</td></tr>'
page=open("cal_template.html").read()
rng=lambda t:(t-IC)/SL
rr="".join(f'<li>{d["label"]}: {rng(d["metrics"]["fwc"][0]):.3f} m (tape {d["dist"]:.3f} m)</li>' for d in D)
for k,v in {"%%A%%":A,"%%B%%":Bs,"%%ROWS%%":tr,"%%SL%%":f"{SL:.2f} ± {SE:.2f}","%%IC%%":f"{IC:.1f}","%%C%%":f"{2/SL*1e9/1e8:.2f}","%%RR%%":rr,"%%PCT%%":f"{(SL/K-1)*100:.0f}"}.items(): page=page.replace(k,v)
open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lidar_calibration.html"),"w").write(page)
print(SL,SE,IC)
