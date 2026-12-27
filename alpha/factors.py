"""Read-only source catalogue. Formula text is data, never evaluated as code."""
import re
import json
import numpy as np
import pandas as pd
from pypdf import PdfReader
from .data import ROOT,sha

DOC=ROOT/'docs/superpowers/specs'
PAPER=DOC/'1601.00991.pdf'
GUIDE=DOC/'rd-agent-long-horizon-adaptation.zh-CN.md'
PAPER_HASH='1f9c21afe32dcb3ee77b31548acdaea00451fbfa1c0ee10c907867bcc736fce9'
GUIDE_HASH='f963b8c0e0f25984ea0014de242acac0e35fc20f7f74b25debdd6c5f3873679a'
BASE=('ROC20','ROC60','ROC120','MA20_120','STD60','BETA60','RSQR60','RESI60','RSV60',
      'MAX20','VMA20_120','VSTD60','CORR60','WVMA60')

def reviews():
    lines=(ROOT/'alpha/RESEARCH38.md').read_text(encoding='utf8').splitlines()
    result={}
    for line in lines:
        if re.match(r'^\|\d{3}\|',line):
            key,mechanism,proposal,reject=line.strip('|').split('|')
            if 'A'+key in result:raise ValueError('duplicate review')
            result['A'+key]=dict(mechanism=mechanism,proposal=proposal,falsification=reject)
    return result

def catalog():
    if sha(PAPER)!=PAPER_HASH or sha(GUIDE)!=GUIDE_HASH:
        raise ValueError('unreviewed reference')
    rows=[]
    notes=reviews()
    for page in PdfReader(PAPER).pages[7:15]:
        body=page.extract_text().split('\n',1)[1].split('A.1. Functions')[0]
        parts=re.split(r'Alpha#(\d+)\s*:',body)
        for num,expr in zip(parts[1::2],parts[2::2]):
            n=int(num)
            formula=' '.join(expr.split())
            norm=re.sub(r'\s+','',formula.lower())
            deps=set(re.findall(r'open|close|high|low|volume|vwap|returns|adv\d+|cap|indclass\.\w+',norm))
            missing=deps & {'vwap','cap'}
            if 'indneutralize' in norm or 'indclass' in norm:
                missing.add('industry')
            if 'adv' in norm:
                missing.add('adv_dollar_volume')
            status='missing_inputs' if missing else 'pending_review'
            if n==6:
                if norm!='(-1*correlation(open,volume,10))':
                    raise ValueError(norm)
                status='executable'
            rows.append(dict(id=f'A{n:03}',parent=None,version=1,kind='original',
                formula=formula,normalized=norm,source=f'1601.00991 p.{page.page_number+1} #{n}',
                inputs=sorted(deps),missing=sorted(missing),status=status,
                assessment='hold for data' if missing else 'manual review before changing windows',
                rank='rank(' in norm,conditional='?' in norm))
            if status=='pending_review':
                from .language import parse
                parse(formula)
                rows[-1].update(status='executable',engine='paper_dsl_v1',
                    assessment='reproduced, hypothesis only',review=notes[f'A{n:03}'])
    if len(notes)!=38:raise ValueError('expected 38 mechanism reviews')
    if [r['id'] for r in rows]!=[f'A{n:03}' for n in range(1,102)]:
        raise ValueError('appendix incomplete')
    for n,name in [(10,'A006'),(60,'A006L')]:
        r=rows[5].copy()
        if n==60:
            r.update(id=name,parent='A006',kind='long',source='guide §2 + A006',
                formula=r['formula'].replace('10','60'),normalized=r['normalized'].replace('10','60'))
            rows.append(r)
        else:
            r=rows[5]
        r.update(window=n,assessment='paired historical validation',units='dimensionless',
            direction='higher first',mechanism='weak open/volume co-movement may precede reversal',
            risk='volume shocks and persistent trends can break reversal',decision='T close')
    guide=GUIDE.read_text(encoding='utf8')
    original=json.loads(re.search(r'\{\s*"ROC20".*?"WVMA60".*?\}',guide,re.S).group())
    if tuple(original)!=BASE:
        raise ValueError('changed baseline')
    for name,expr in original.items():
        rows.append(dict(id=name,parent=None,version=1,kind='baseline',source='guide §3.1',
            formula=expr,normalized=expr.replace(' ',''),status='executable',
            inputs=sorted(set(re.findall(r'\$(\w+)',expr))),missing=[]))
    return rows

def neutral(x,groups):
    g=x.T.groupby(groups)
    return (x.T-g.transform('mean')).where(g.transform('count')>1).T

def rank_last(x,n):
    return x.rolling(n).rank(method='average',pct=True)

def decay(x,n):
    w=np.arange(1.,n+1)
    return x.rolling(n).apply(lambda a:a@w/w.sum(),raw=True)

def corr(x,y,n):
    a,b=x.rolling(n),y.rolling(n)
    return a.corr(y).where((a.max()>a.min())&(b.max()>b.min()))

def log_volume_corr(c,v,unit):
    # Use a SINGLE share unit throughout each trailing window, as of its last date.
    result=corr(c,np.log1p(v),60)
    if unit is not None:
        for scale in np.unique(unit):
            if scale!=1:
                result=result.mask(unit.eq(scale),corr(c,np.log1p(v*scale),60))
    return result

def features(p):
    c,h,l,v=p['close'],p['high'],p['low'],p['volume']
    t=pd.DataFrame(np.broadcast_to(np.arange(len(c))[:,None],c.shape),index=c.index,columns=c.columns)
    slope=c.rolling(60).cov(t)/t.rolling(60).var()
    bottom=l.rolling(60).min()
    w=(c/c.shift()-1).abs()*v
    def ratio(x):
        return x.rolling(60).std()/(x.rolling(60).mean()+1e-12)
    f={f'ROC{n}':c.shift(n)/c for n in (20,60,120)}
    f.update(MA20_120=c.rolling(20).mean()/c.rolling(120).mean(),
        STD60=c.rolling(60).std()/c,BETA60=slope/c,RSQR60=corr(c,t,60)**2,
        RESI60=(c-c.rolling(60).mean()-29.5*slope)/c,
        RSV60=(c-bottom)/(h.rolling(60).max()-bottom+1e-12),
        MAX20=(h/c-1).rolling(20).max(),
        VMA20_120=v.rolling(20).mean()/(v.rolling(120).mean()+1e-12),
        VSTD60=ratio(v),CORR60=log_volume_corr(c,v,p.get('volume_unit')),WVMA60=ratio(w),
        A006=-corr(p['open'],v,10),A006L=-corr(p['open'],v,60))
    return {k:x.replace([np.inf,-np.inf],np.nan) for k,x in f.items()}
