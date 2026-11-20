import json,os,sys,glob,collections,warnings
warnings.filterwarnings('ignore')
sys.path.insert(0,os.path.expanduser('~/Desktop/code/yukon-model'))
from census import gitio,records
from pathlib import Path
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import balanced_accuracy_score
R=os.path.expanduser('~/Desktop/code/yukon-model')
bs={b['name']:b for b in json.load(open(R+'/data/raw/2026-11-20/benchmarks.json'))['benchmarks']}
mir={}
for f in glob.glob(R+'/work/mirrors/*/census-complete.json'):
    for i in json.load(open(f))['benchmarks']: mir[i]=Path(f).parent
C=collections.Counter
print('%-40s %5s %5s | test p/r/f   | 3-class bal.acc: chance | diff head (~256 tok) | diff up to 20k chars | fail-vs-not: head | full'%('benchmark','train','test'))
for name in sys.argv[1:]:
    b=bs[name]; paths=records.repo_paths(b); m=mir[b['id']]
    rows=[json.loads(l) for l in open(R+'/data/census/2026-11-20/rows/%s.jsonl'%b['id'])]
    rows=[r for r in rows if r['recoverable'] and r['outcome'] in('promoted','rejected','failed')]
    step=max(1,len(rows)//2500); rows=rows[::step]
    head=[];full=[]
    for r in rows:
        t=gitio.diff_text(m,r['parent'],r['commit'],paths).decode('utf-8','replace')
        head.append(t[:900]); full.append(t[:20000])
    k=len(rows)*80//100; y=[r['outcome'] for r in rows]; ytr,yte=y[:k],y[k:]
    def fit(X,ytr,yte):
        v=TfidfVectorizer(analyzer='word',token_pattern=r'[A-Za-z_][A-Za-z_0-9]+|[^\sA-Za-z0-9]',ngram_range=(1,2),min_df=2,max_features=80000,sublinear_tf=True)
        Xtr=v.fit_transform(X[:k]); Xte=v.transform(X[k:])
        return balanced_accuracy_score(yte,LogisticRegression(max_iter=400,class_weight='balanced').fit(Xtr,ytr).predict(Xte))
    c=C(yte); a1=fit(head,ytr,yte); a2=fit(full,ytr,yte)
    b1=[('failed' if v=='failed' else 'ok') for v in ytr]; b2=[('failed' if v=='failed' else 'ok') for v in yte]
    f1=fit(head,b1,b2) if len(set(b1))==2 and len(set(b2))==2 else float('nan'); f2=fit(full,b1,b2) if len(set(b1))==2 and len(set(b2))==2 else float('nan')
    print('%-40s %5d %5d | %3d/%4d/%3d |        %.2f           |        %.2f          |        %.2f          |      %.2f        | %.2f'%(name[:40],k,len(rows)-k,c['promoted'],c['rejected'],c['failed'],1/len(set(yte)),a1,a2,f1,f2)); sys.stdout.flush()
