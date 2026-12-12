"""Rough sizing of compressor weather cost (docs/chiller_site_design.md, section 2). SIMULATED; no index used."""
import glob

import numpy as np
import pandas as pd

from wxhedge.features.psychrometrics import wet_bulb_c
cap=lambda x,y:1.042261+2.644821e-3*x-1.468026e-3*x*x+1.366256e-2*y-8.302334e-4*y*y+1.573579e-3*x*y
eft=lambda x,y:1.026340-1.612819e-2*x-1.092591e-3*x*x-1.784393e-2*y+7.961842e-4*y*y-9.586049e-5*x*y
epl=lambda p:.118888+.6723542*p+.2068754*p*p
def chiller_kw(twb,load=1000.,x=10.,appr=3.33,design=1100.):
    y=np.clip(twb+appr,12.78,32.22)
    q=1406.6*cap(x,y)*(design/1406.6)          # plant scaled to 1.1 MW reference capacity
    plr=np.clip(load/q,.2,1.04)
    return q/6.04*eft(x,y)*epl(plr)
for t in (5,10,15,20,25,27): print("Twb",t,"chiller kW per MW IT %.0f"%chiller_kw(t))
den=pd.read_parquet("data/processed/ghcnh_USW00003017_hourly.parquet")["twb_c"]
f=[]
for p in sorted(glob.glob("data/raw/miami/*_raw.csv")):
    d=pd.read_csv(p,low_memory=False,usecols=lambda c:c in("DATE","TMP","DEW","REPORT_TYPE"))
    f.append(d)
m=pd.concat(f); m["DATE"]=pd.to_datetime(m.DATE)
for c in("TMP","DEW"):
    s=m[c].astype(str).str.split(",",expand=True); v=pd.to_numeric(s[0],errors="coerce")/10
    m[c]=v.where((v<60)&s[1].isin(list("01459")))
m=m.dropna(subset=["TMP","DEW"]).set_index("DATE").sort_index()[["TMP","DEW"]].resample("h").first()
e=lambda t:np.exp(17.625*t/(243.04+t)); rh=(100*e(m.DEW)/e(m.TMP)).clip(1,100)
ok=rh.notna(); mia=pd.Series(wet_bulb_c(m.TMP[ok].values,rh[ok].values,101325.),index=m.index[ok])
for n,s,pr in(("Denver",den.dropna(),.045),("Miami",mia,.05301)):
    s=s[s.index.year>=(1996 if n=="Denver" else 2016)]
    k=pd.Series(chiller_kw(s.values),index=s.index.tz_localize(None) if s.index.tz else s.index)
    g=k.groupby(k.index.to_period("M")); mo=g.mean()[g.count()>=600]
    a=mo-mo.groupby(mo.index.month).transform("mean")
    print(n,"months",len(mo),"mean chiller kW/MW %.0f"%mo.mean(),"anomaly SD kW %.2f"%a.std(),"=> energy $/month per MW: SD %.0f, mean %.0f ; 1MW IT energy bill %.0f"%(a.std()*730*pr,mo.mean()*730*pr,1000*730*pr))
