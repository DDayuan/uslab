"""Independent, explicit equations for the fixture. No parser or production operators."""
import numpy as np
import pandas as pd

def reference(p):
    o,c,h,l,v=(p[k] for k in ('open','close','high','low','volume'))
    r=c.pct_change(fill_method=None)
    rank=lambda x:x.rank(axis=1).div(x.count(axis=1),axis=0)
    ts=lambda x,n:x.rolling(n).apply(lambda a:((a<a[-1]).sum()+((a==a[-1]).sum()+1)/2)/n,raw=True)
    arg=lambda x,n:x.rolling(n).apply(lambda a:np.argmax(a)+1,raw=True)
    scale=lambda x:x.div(x.abs().sum(axis=1),axis=0)
    S=lambda x,n:x.rolling(n).sum()
    sd=lambda x,n:x.rolling(n).std()
    corr=lambda x,y,n:x.rolling(n).corr(y).where((x.rolling(n).max()>x.rolling(n).min())&(y.rolling(n).max()>y.rolling(n).min()))
    d=c.diff()
    out={}
    out[1]=rank(arg(c.mask(r<0,sd(r,20))**2,5))-.5
    out[2]=-corr(rank(np.log(v).diff(2)),rank(c/o-1),6)
    out[3]=-corr(rank(o),rank(v),10)
    out[4]=-ts(rank(l),9)
    out[8]=-rank((S(o,5)*S(r,5)).diff(10))
    for k,n in [(9,5),(10,4)]:
        z=d.where((d.rolling(n).min()>0)|(d.rolling(n).max()<0),-d)
        out[k]=z if k==9 else rank(z)
    out[12]=-d*np.sign(v.diff())
    for k,x in [(13,c),(16,h)]:
        out[k]=-rank(rank(x).rolling(5).cov(rank(v)))
    out[14]=-rank(r.diff(3))*corr(o,v,10)
    out[15]=-S(rank(corr(rank(h),rank(v),3)),3)
    out[18]=-rank(sd(abs(c-o),5)+c-o+corr(c,o,10))
    out[19]=-np.sign(c.diff(7))*(1+rank(S(r,250)))
    out[20]=-rank(o-h.shift())*rank(o-c.shift())*rank(o-l.shift())
    out[22]=-corr(h,v,5).diff(5)*rank(sd(c,20))
    out[23]=-h.diff(2).where(h>h.rolling(20).mean(),0)
    out[24]=(c.rolling(100).min()-c).where(c.rolling(100).mean().diff(100)/c.shift(100)<=.05,-c.diff(3))
    out[26]=-corr(ts(v,5),ts(h,5),5).rolling(3).max()
    # Monotone re-ranking and one-observation products/sums are identities here.
    out[29]=rank(scale(np.log(rank(-c.diff(5)).rolling(2).min()))).rolling(5).min()+ts(-r.shift(6),5)
    out[30]=(1-rank(S(np.sign(d),3)))*S(v,5)/S(v,20)
    out[33]=rank(o/c)
    out[34]=rank(-(sd(r,2)/sd(r,5)).rank(axis=1)-d.rank(axis=1))
    out[35]=ts(v,32)*(1-ts(c+h-l,16))*(1-ts(r,32))
    out[37]=rank(corr((o-c).shift(),c,200))+rank(o-c)
    out[38]=-rank(ts(c,10))*rank(c/o)
    out[40]=-rank(sd(h,10))*corr(h,v,10)
    out[44]=-corr(h,rank(v),5)
    out[45]=-rank(c.rolling(20).mean().shift(5))*np.sign(d*v.diff())*rank(np.sign(c.diff(5)*c.diff(20)))
    a=(c.shift(20)-2*c.shift(10)+c)/10
    out[46]=(-d).mask(a<0,1).mask(a>.25,-1)
    out[49]=(-d).mask(a<-.1,1)
    out[51]=(-d).mask(a<-.05,1)
    out[52]=-l.rolling(5).min().diff(5)*rank(S(r.shift(20),220))*ts(v,5)
    out[53]=((h-c)/(c-l)).diff(9)
    out[54]=-(c-l)/(h-l)*(o/c)**5
    low=l.rolling(12).min()
    out[55]=-corr(rank((c-low)/(h.rolling(12).max()-low)),rank(v),6)
    out[60]=scale(rank(arg(c,10)))-2*scale(rank((2*c-l-h)/(h-l)*v))
    out[101]=(c-o)/(h-l+.001)
    return {f'A{n:03}':x for n,x in out.items()}
