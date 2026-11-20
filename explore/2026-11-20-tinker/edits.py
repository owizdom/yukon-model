# Promoted submissions as (code before -> code after) edit rows at hunk level.
# How many fit uli's window, and how much do past promoted edits help predict future ones (xz, no model)?
import json,os,sys,glob,subprocess,collections,lzma,random
sys.path.insert(0,os.path.expanduser('~/Desktop/code/yukon-model'))
from census import records,tokens
from pathlib import Path
R=os.path.expanduser('~/Desktop/code/yukon-model')
T=os.path.expanduser('~/.cache/huggingface/hub/models--Qwen3.5-9B/snapshots/.revision-d049f1380d3f4d51e6b2a107b5ed9daf3abd764992eb1d83e38a928302e80bf0/tokenizer.json')
count=tokens.load(T)
bs={b['name']:b for b in json.load(open(R+'/data/raw/2026-11-20/benchmarks.json'))['benchmarks']}
mir={}
for f in glob.glob(R+'/work/mirrors/*/census-complete.json'):
    for i in json.load(open(f))['benchmarks']: mir[i]=Path(f).parent
def hunks(m,p,c,paths):
    raw=subprocess.run(['git','-C',str(m),'--literal-pathspecs','diff','--no-color','--no-ext-diff','--no-textconv','--no-renames','-U2',p,c,'--',*paths],capture_output=True).stdout.decode('utf-8','replace')
    out=[];path=None;cur=None
    for ln in raw.split('\n'):
        if ln.startswith('+++ '): path=ln[6:]
        elif ln.startswith('@@'):
            if cur: out.append(cur)
            cur={'path':path,'before':[],'after':[]}
        elif cur is not None and ln[:1] in(' ','-','+') and not ln.startswith(('--- ','+++ ')):
            if ln[0] in ' -': cur['before'].append(ln[1:])
            if ln[0] in ' +': cur['after'].append(ln[1:])
    if cur: out.append(cur)
    return out
xz=lambda b: len(lzma.compress(b,preset=9|lzma.PRESET_EXTREME))
def cond(train,test): return xz(train+test)-xz(train)
store={}
print('%-36s promoted | hunks | hunk rows that fit 256 tok (before+after+path) | supervised tokens in them | xz bytes of FUTURE promoted edits: alone -> given past promoted edits (saving) | given same amount of another challenge'%'benchmark')
names=sys.argv[1:]
for name in names:
    b=bs[name]; paths=records.repo_paths(b); m=mir[b['id']]
    rows=[json.loads(l) for l in open(R+'/data/census/2026-11-20/rows/%s.jsonl'%b['id'])]
    pro=[r for r in rows if r['recoverable'] and r['outcome']=='promoted']
    H=[]
    for r in pro:
        if r['diff_bytes'] and r['diff_bytes']>3_000_000: continue
        for h in hunks(m,r['parent'],r['commit'],paths):
            bt='\n'.join(h['before']); at='\n'.join(h['after'])
            if len(bt)+len(at)>4000 or not at.strip(): continue
            nb=count('@ %s\n%s'%(h['path'],bt)); na=count(at)
            H.append((r['created_at'],bt,at,nb,na))
    k=len(H)*80//100
    fit=[h for h in H if h[3]+h[4]<=220]
    tr=('\n'.join(h[1]+'\n=>\n'+h[2] for h in H[:k])).encode(); te=('\n'.join(h[2] for h in H[k:])).encode()
    store[name]=(tr,te,len(H),len(fit),sum(h[4] for h in fit),len(pro))
for name in names:
    tr,te,nh,nf,sup,npro=store[name]
    others=[n for n in names if n!=name and len(store[n][0])>0]
    ctrl=b''.join(store[n][0] for n in others)[:len(tr)] if others else b''
    alone=xz(te) if te else 0; given=cond(tr,te) if te else 0; gctrl=cond(ctrl,te) if te and ctrl else 0
    print('%-36s %5d    | %6d | %6d (%.0f%%)                              | %8d                 | %8d -> %8d (%.0f%% smaller)                                        | %8d (%.0f%% smaller)'%(name[:36],npro,nh,nf,100*nf/max(nh,1),sup,alone,given,100*(1-given/max(alone,1)),gctrl,100*(1-gctrl/max(alone,1)))); sys.stdout.flush()
