# Outcome probe restricted to changes that fit entirely inside uli's 256-token window.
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
print('%-36s rows-that-fit | class mix all p/r/f | train test | test p/r/f | chance | word model | char model'%'benchmark')
for name in sys.argv[1:]:
    b=bs[name]; paths=records.repo_paths(b); m=mir[b['id']]
    rows=[json.loads(l) for l in open(R+'/data/census/2026-11-20/rows/%s.jsonl'%b['id'])]
    rows=[r for r in rows if r['recoverable'] and r['outcome'] in('promoted','rejected','failed') and r['diff_tokens'] is not None and r['diff_tokens']<=256]
    X=[gitio.diff_text(m,r['parent'],r['commit'],paths).decode('utf-8','replace') for r in rows]
    y=[r['outcome'] for r in rows]; k=len(rows)*80//100; ytr,yte=y[:k],y[k:]
    if len(set(ytr))<2 or len(set(yte))<2: print(name,len(rows),'not enough classes'); continue
    def fit(an,ng,tp=None):
        kw=dict(analyzer=an,ngram_range=ng,min_df=2,max_features=80000,sublinear_tf=True)
        if tp: kw['token_pattern']=tp
        v=TfidfVectorizer(**kw); Xtr=v.fit_transform(X[:k]); Xte=v.transform(X[k:])
        return balanced_accuracy_score(yte,LogisticRegression(max_iter=500,class_weight='balanced').fit(Xtr,ytr).predict(Xte))
    ca=C(y); c=C(yte)
    print('%-36s %5d         | %4d/%4d/%4d      | %4d %4d  | %3d/%3d/%3d | %.2f   | %.2f       | %.2f'%(name[:36],len(rows),ca['promoted'],ca['rejected'],ca['failed'],k,len(rows)-k,c['promoted'],c['rejected'],c['failed'],1/len(set(yte)),fit('word',(1,2),r'[A-Za-z_][A-Za-z_0-9]+|[^\sA-Za-z0-9]'),fit('char_wb',(2,5)))); sys.stdout.flush()
