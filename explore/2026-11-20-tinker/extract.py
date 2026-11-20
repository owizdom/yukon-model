# Cache, per benchmark, time-ordered usable rows with: label bucket, two diff encodings, token counts.
import json,os,sys,glob,subprocess,collections,re,pickle
sys.path.insert(0,os.path.expanduser('~/Desktop/code/yukon-model'))
from census import records,tokens
from pathlib import Path
R=os.path.expanduser('~/Desktop/code/yukon-model'); OUT=Path(sys.argv[1]); OUT.mkdir(exist_ok=True)
T=os.path.expanduser('~/.cache/huggingface/hub/models--Qwen3.5-9B/snapshots/.revision-d049f1380d3f4d51e6b2a107b5ed9daf3abd764992eb1d83e38a928302e80bf0/tokenizer.json')
count=tokens.load(T)
bs={b['name']:b for b in json.load(open(R+'/data/raw/2026-11-20/benchmarks.json'))['benchmarks']}
mir={}
for f in glob.glob(R+'/work/mirrors/*/census-complete.json'):
    for i in json.load(open(f))['benchmarks']: mir[i]=Path(f).parent
def git(m,*a): return subprocess.run(['git','-C',str(m),'--literal-pathspecs',*a],capture_output=True).stdout.decode('utf-8','replace')
def dense(m,p,c,paths):
    # changed lines only, no context, no index/hunk headers; one "@ path" line per file
    raw=git(m,'diff','--no-color','--no-ext-diff','--no-textconv','--no-renames','-U0',p,c,'--',*paths)
    out=[]
    for ln in raw.split('\n'):
        if ln.startswith('+++ '): out.append('@ '+ln[6:])
        elif ln.startswith(('diff --git','index ','--- ','@@','new file','deleted file','similarity','rename','Binary')): continue
        elif ln.startswith(('+','-')) and ln[1:].strip(): out.append(ln[0]+ln[1:].strip())
    return '\n'.join(out)
for name in sys.argv[2:]:
    b=bs[name]; paths=records.repo_paths(b); m=mir[b['id']]; d=b['direction']
    rows=[json.loads(l) for l in open(R+'/data/census/2026-11-20/rows/%s.jsonl'%b['id'])]
    keep=[]
    for r in rows:
        if not r['recoverable']: continue
        if r['outcome']=='failed': lab='breaks'
        elif r['outcome']=='promoted': lab='wins'
        elif r['outcome']=='rejected' and r['score'] is not None and r['frontier_score'] not in (None,0):
            gap=(r['score']-r['frontier_score'])/abs(r['frontier_score']); gap=gap if d=='-' else -gap
            lab='far' if gap>=0.01 else 'near'
        else: continue
        keep.append((r,lab))
    step=max(1,len(keep)//2500); keep=keep[::step]
    data=[]
    for r,lab in keep:
        u3=git(m,'diff','--no-color','--no-ext-diff','--no-textconv','--no-renames','--abbrev=7','-U3',r['parent'],r['commit'],'--',*paths)
        dn=dense(m,r['parent'],r['commit'],paths)
        data.append(dict(id=r['id'],t=r['created_at'],solver=r['solver'],lab=lab,u3=u3[:6000],dense=dn[:6000],tok_u3=r['diff_tokens'],tok_dense=count(dn) if len(dn)<400000 else None,files=r['diff_files'],bytes=r['diff_bytes']))
    pickle.dump(data,open(OUT/(name.replace('/','__')+'.pkl'),'wb'))
    c=collections.Counter(x['lab'] for x in data); n=len(data)
    fit=lambda k,lim: sum(1 for x in data if x[k] is not None and x[k]<=lim)
    med=lambda k: sorted((x[k] if x[k] is not None else 10**9) for x in data)[n//2]
    print('%-40s n=%4d wins/near/far/breaks=%d/%d/%d/%d | median tokens raw %s -> dense %s | fit in 200 tok: raw %d (%.0f%%) -> dense %d (%.0f%%)'%(name[:40],n,c['wins'],c['near'],c['far'],c['breaks'],med('tok_u3'),med('tok_dense'),fit('tok_u3',200),100*fit('tok_u3',200)/n,fit('tok_dense',200),100*fit('tok_dense',200)/n)); sys.stdout.flush()
