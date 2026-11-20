# Control: do past WINNING edits predict future winning edits better than past LOSING edits of the same challenge do?
import json,os,sys,glob,subprocess,lzma,random
sys.path.insert(0,os.path.expanduser('~/Desktop/code/yukon-model'))
from census import records
from pathlib import Path
R=os.path.expanduser('~/Desktop/code/yukon-model')
bs={b['name']:b for b in json.load(open(R+'/data/raw/2026-11-20/benchmarks.json'))['benchmarks']}
mir={}
for f in glob.glob(R+'/work/mirrors/*/census-complete.json'):
    for i in json.load(open(f))['benchmarks']: mir[i]=Path(f).parent
def added(m,p,c,paths,pairs=False):
    raw=subprocess.run(['git','-C',str(m),'--literal-pathspecs','diff','--no-color','--no-ext-diff','--no-textconv','--no-renames','-U0',p,c,'--',*paths],capture_output=True).stdout.decode('utf-8','replace')
    keep=[]
    for ln in raw.split('\n'):
        if ln.startswith(('+++','---','diff --git','index ','@@')): continue
        if ln[:1]=='+' or (pairs and ln[:1]=='-'): keep.append(ln)
    return '\n'.join(keep)
xz=lambda b: len(lzma.compress(b,preset=9|lzma.PRESET_EXTREME))
cond=lambda tr,te: xz(tr+te)-xz(tr)
print('%-34s future winning lines, xz bytes: alone | given past WINNING edits | given same bytes of past LOSING (>1%% worse) edits | given same bytes of past NEAR-MISS edits || future LOSING lines given past winning | given past losing'%'benchmark')
for name in sys.argv[1:]:
    b=bs[name]; paths=records.repo_paths(b); m=mir[b['id']]; d=b['direction']
    rows=[json.loads(l) for l in open(R+'/data/census/2026-11-20/rows/%s.jsonl'%b['id'])]
    rows=[r for r in rows if r['recoverable'] and (r['diff_bytes'] or 0)<400000]
    def lab(r):
        if r['outcome']=='promoted': return 'win'
        if r['outcome']=='rejected' and r['score'] is not None and r['frontier_score'] not in(None,0):
            g=(r['score']-r['frontier_score'])/abs(r['frontier_score']); g=g if d=='-' else -g
            return 'far' if g>=0.01 else 'near'
        return None
    L=[(r,lab(r)) for r in rows]; wins=[r for r,l in L if l=='win']; k=len(wins)*80//100
    cut=wins[k]['created_at']
    past=lambda l:[r for r,x in L if x==l and r['created_at']<cut]; fut=lambda l:[r for r,x in L if x==l and r['created_at']>=cut]
    random.seed(3)
    def blob(rs,pairs,limit=None):
        rs=list(rs); out=b''
        if limit: random.shuffle(rs)
        for r in rs:
            out+=(added(m,r['parent'],r['commit'],paths,pairs)+'\n').encode()
            if limit and len(out)>=limit: return out[:limit]
        return out
    W=blob(past('win'),True); te=blob(fut('win'),False)
    F=blob(past('far'),True,len(W)); N=blob(past('near'),True,len(W))
    fl=fut('far'); random.shuffle(fl); teL=blob(fl[:max(1,len(fut('win')))],False)[:len(te)]
    a=xz(te); gw=cond(W,te); gf=cond(F,te) if len(F)>=len(W)*0.9 else None; gn=cond(N,te) if len(N)>=len(W)*0.9 else None
    lw=cond(W,teL); lf=cond(F,teL) if gf is not None else None
    pc=lambda x,base: 'n/a' if x is None else '%d (%.0f%% smaller)'%(x,100*(1-x/base))
    print('%-34s %7d | %s | %s | %s || losing alone %d: %s | %s   [past bytes %d; wins train/test %d/%d]'%(name[:34],a,pc(gw,a),pc(gf,a),pc(gn,a),xz(teL),pc(lw,xz(teL)),pc(lf,xz(teL)),len(W),k,len(wins)-k)); sys.stdout.flush()
