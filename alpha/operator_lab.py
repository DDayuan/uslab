"""Restricted Python math -> a single WASM f64 function. Never execute submitted Python."""
import ast,base64,hashlib,itertools,json,math,operator,os,shutil,subprocess,sys
from pathlib import Path
OPS={ast.Add:(0xa0,operator.add),ast.Sub:(0xa1,operator.sub),ast.Mult:(0xa2,operator.mul),
     ast.Div:(0xa3,operator.truediv)}
PARAMS=['x','y','z']

def compile_math(source):
    if not isinstance(source,str) or len(source)>512 or not source.isascii():raise ValueError('invalid source')
    try:module=ast.parse(source)
    except SyntaxError:raise ValueError('syntax')
    if len(module.body)!=1 or not isinstance(module.body[0],ast.FunctionDef):raise ValueError('one function')
    fn=module.body[0]
    a=fn.args
    if (fn.name!='operator' or fn.decorator_list or fn.returns or getattr(fn,'type_params',None)
        or [q.arg for q in a.args]!=PARAMS or any(q.annotation for q in a.args)
        or a.defaults or a.vararg or a.kwarg or a.kwonlyargs or a.posonlyargs or len(fn.body)!=1
        or not isinstance(fn.body[0],ast.Return) or len(list(ast.walk(module)))>72):
        raise ValueError('require a single return, signature operator(x,y,z)')
    used=set()
    def emit(node):
        if isinstance(node,ast.Name) and node.id in PARAMS:
            i=PARAMS.index(node.id)
            used.add(i)
            return bytes([0x20,i]),lambda values:values[i]
        if isinstance(node,ast.UnaryOp) and isinstance(node.op,ast.USub):
            code,ref=emit(node.operand)
            return code+bytes([0x9a]),lambda values:-ref(values)
        if (isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id=='abs'
            and len(node.args)==1 and not node.keywords):
            code,ref=emit(node.args[0])
            return code+bytes([0x99]),lambda values:abs(ref(values))
        if isinstance(node,ast.BinOp) and type(node.op) in OPS:
            left,lref=emit(node.left)
            right,rref=emit(node.right)
            opcode,fun=OPS[type(node.op)]
            return left+right+bytes([opcode]),lambda values:fun(lref(values),rref(values))
        raise ValueError('unapproved expression')
    expr,ref=emit(fn.body[0].value)
    if len(used)<2 or len(expr)>90:raise ValueError('size or input count')
    # Fixed module: no imports, WASI, linear memory, tables, calls or control flow.
    def section(tag,b):return bytes([tag,len(b)])+b
    wasm=bytes.fromhex('0061736d01000000')
    wasm+=section(1,bytes.fromhex('0160037c7c7c017c'))
    wasm+=section(3,bytes([1,0]))
    wasm+=section(7,bytes([1,1,102,0,0]))
    body=bytes([0])+expr+bytes([11])
    wasm+=section(10,bytes([1,len(body)])+body)
    return wasm,ref

def trial(source):
    result=dict(promoted=False,engine='wasm_f64_no_imports',status='rejected')
    try:
        wasm,ref=compile_math(source)
        cases=list(itertools.product([-1.,0.,.5,1.],repeat=3))
        req=dict(wasm=base64.b64encode(wasm).decode(),cases=cases)
        result.update(hash=hashlib.sha256(wasm).hexdigest(),cases=len(cases))
        runtime=shutil.which('node')
        if not runtime:return dict(result,status='proposal_only',reason='no WASM runtime')
        job=subprocess.run([runtime,'--max-old-space-size=32',str(Path(__file__).with_name('scalar.cjs'))],
            env={k:v for k,v in os.environ.items() if k.upper()=='SYSTEMROOT'},
            input=json.dumps(req),capture_output=True,text=True,timeout=5)
        if job.returncode:return dict(result,status='proposal_only',reason='isolated test unavailable')
        values=json.loads(job.stdout)
        if len(values)!=len(cases) or any(x is None or not math.isfinite(x) or x!=ref(c)
                                           for x,c in zip(values,cases)):
            raise ValueError('nonfinite output or oracle disagreement')
        if len(set(values))<2:raise ValueError('no variation')
        return dict(result,status='pending_human_review')
    except (ValueError,ArithmeticError,RecursionError) as exc:return dict(result,reason=str(exc))
    except (OSError,subprocess.TimeoutExpired):return dict(result,status='proposal_only',reason='runtime unavailable')

def revise(previous,source):
    result=trial(source)
    if result.get('status')!='pending_human_review':return result
    if result['hash']==trial(previous).get('hash'):
        return dict(result,status='rejected',reason='duplicate')
    _,fn=compile_math(source)
    for i in range(3):
        if not any(fn(row[:i]+(0.,)+row[i+1:])!=fn(row)
                   for row in itertools.product([-1.,.5,1.],repeat=3)):
            return dict(result,status='rejected',reason='unused argument')
    return result

if __name__=='__main__':
    source=Path(sys.argv[1]).read_text(encoding='utf8')
    print(json.dumps(trial(source)))
