"""Bounded, non-Python expression language for the paper and local factor proposals."""
import re
import numpy as np
import pandas as pd

FIELDS={'open','close','high','low','volume','returns'}
ROLL={'delay','delta','ts_rank','ts_min','min','ts_max','max','ts_argmax','sum','product','stddev','mean','decay_linear'}
PAIR={'covariance','correlation'}
SINGLE={'log','abs','sign','scale','rank'}
PRECEDENCE={'||':1,'<':2,'>':2,'==':2,'+':3,'-':3,'*':4,'/':4,'^':5}
TOKEN=re.compile(r'\d+\.?\d*|\.\d+|[a-z][a-z0-9_]*|==|\|\||[(),+\-*/^<>?:]')
# Resource limits, never used for ranking or clipping financial values.
def parse(expr,fields=FIELDS):
    if not isinstance(expr,str) or not 0<len(expr)<=1600:raise ValueError('length')
    tokens=[]
    for part in expr.lower().split():
        t=TOKEN.findall(part)
        if ''.join(t)!=part:raise ValueError('unknown token')
        tokens.extend(t)
    if not 1<=len(tokens)<=360:raise ValueError('tokens')
    tokens.append('END')
    pos=0
    def take(expected=None):
        nonlocal pos
        val=tokens[pos]
        if val=='END' or (expected and val!=expected):raise ValueError('expected '+str(expected))
        pos+=1
        return val
    def expression(level=0,depth=0):
        if depth>48:raise ValueError('depth')
        sub=lambda n=0:expression(n,depth+1)
        op=take()
        if op=='(':
            x=sub()
            take(')')
        elif op=='-':x=('neg',sub(6))
        elif op[0].isdigit() or op[0]=='.':
            x=float(op)
            if not np.isfinite(x) or x>1000:raise ValueError('constant')
        elif op in fields:x=op
        elif op in SINGLE|ROLL|PAIR|{'signedpower'}:
            take('(')
            args=[sub()]
            while tokens[pos]==',':
                take(',')
                args.append(sub())
            take(')')
            arity=3 if op in PAIR else 1 if op in SINGLE else 2
            if len(args)!=arity or any(isinstance(z,float) for z in args[:2 if op in PAIR else 1]):
                raise ValueError('arity or type')
            if op not in SINGLE:
                n=args[-1]
                if not isinstance(n,float) or not n.is_integer() or not 1<=n<=(5 if op=='signedpower' else 252):
                    raise ValueError('window or power')
                args[-1]=int(n)
            x=(op,*args)
        else:raise ValueError('unsupported field/operator '+op)
        while PRECEDENCE.get(tokens[pos],-1)>=level:
            symbol=take()
            y=sub(PRECEDENCE[symbol]+1)
            if symbol=='^' and (not isinstance(y,float) or not y.is_integer() or not 1<=y<=5):
                raise ValueError('exponent')
            x=(symbol,x,y)
        if level==0 and tokens[pos]=='?':
            take('?')
            a=sub()
            take(':')
            x=('if',x,a,sub())
        return x
    tree=expression()
    if tokens[pos]!='END' or isinstance(tree,float):raise ValueError('incomplete expression')
    return tree

def pair(x,y,n,op):
    if op=='covariance':return x.rolling(n).cov(y)
    if n==2:
        a,b=x.diff(),y.diff()
        return (np.sign(a)*np.sign(b)).where((a!=0)&(b!=0))
    # Reject constant windows explicitly, including floating point residual noise.
    a,b=x.rolling(n),y.rolling(n)
    value=a.corr(y)
    return value.where((a.max()>a.min())&(b.max()>b.min()))

def apply(op,*args):
    a=args[0]
    b=args[1] if len(args)>1 else None
    if op in PAIR:return pair(a,b,args[2],op)
    if op=='rank':return a.rank(axis=1,pct=True,method='average')
    if op=='scale':return a.div(a.abs().sum(axis=1).replace(0,np.nan),axis=0)
    if op=='abs':return abs(a)
    if op=='log':return np.log(a.where(a>0))
    if op=='sign':return np.sign(a)
    if op=='neg':return -a
    if op in ('^','signedpower'):return a**int(b)
    if op=='delay':return a.shift(b)
    if op=='delta':return a.diff(b)
    if op in ROLL:
        r=a.rolling(b,min_periods=b)
        if op=='ts_rank':return r.rank(method='average',pct=True)
        if op in ('min','ts_min'):return r.min()
        if op in ('max','ts_max'):return r.max()
        if op=='ts_argmax':return r.apply(np.argmax,raw=True)+1
        if op=='sum':return r.sum()
        if op=='mean':return r.mean()
        if op=='stddev':return r.std(ddof=1)
        if op=='product':return r.apply(np.prod,raw=True)
        if op=='decay_linear':
            w=np.arange(1.,b+1)
            return r.apply(lambda z:z@w/w.sum(),raw=True)
    if op=='+':return a+b
    if op=='-':return a-b
    if op=='*':return a*b
    if op=='/':
        if isinstance(b,pd.DataFrame):return a/b.where(b.ne(0))
        if b==0:raise ValueError('zero divisor')
        return a/b
    if op=='if':
        if not isinstance(a,pd.DataFrame):raise ValueError('missing condition')
        return pd.DataFrame(np.where(a.eq(1),b,args[2]),index=a.index,columns=a.columns).where(a.notna())
    if op in ('<','>','==','||'):
        z={'<':np.less,'>':np.greater,'==':np.equal,'||':np.logical_or}[op](a,b)
        return z.astype(float).where(pd.notna(a)&pd.notna(b))
    raise ValueError('unsupported operation')

def evaluate(tree,fields,cache=None):
    memo={} if cache is None else cache
    def visit(x):
        if isinstance(x,str):return fields[x]
        if not isinstance(x,tuple):return x
        if x not in memo:
            # A034. Cross-multiply rank denominators before the outer rank.
            # Otherwise e.g. (3+4)/12 and (1+6)/12 can become distinct floats.
            match x:
                case ('rank', ('+', ('-', 1., ('rank', lhs)), ('-', 1., ('rank', rhs)))):
                    a,b=visit(lhs),visit(rhs)
                    total=a.rank(axis=1).mul(b.count(axis=1),axis=0)+b.rank(axis=1).mul(a.count(axis=1),axis=0)
                    y=apply('rank',-total)
                case _:
                    y=apply(x[0],*(visit(child) for child in x[1:]))
            if isinstance(y,pd.DataFrame):y=y.where(np.isfinite(y))
            memo[x]=y
        return memo[x]
    with np.errstate(all='ignore'):
        result=visit(tree)
    if not isinstance(result,pd.DataFrame):raise ValueError('not a panel')
    return result
