import json,os,re,collections,sys
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import balanced_accuracy_score
base=os.path.expanduser('~/Desktop/code/yukon-model/data/raw/2026-11-20')
bs=json.load(open(base+'/benchmarks.json'))['benchmarks']
C=collections.Counter
def oc(s):
    if s['status']=='accepted' and s.get('promotionStatus')=='promoted': return 'promoted'
    return s['status'] if s['status'] in('rejected','failed') else None
def body(note):
    n=re.sub(r'^(Model|Harness):.*\n','',note or '',flags=re.M).strip()
    return n
def title(note):
    h=re.search(r'^#\s+(.+)$',note or '',re.M); return h.group(1).strip() if h else ''
stepb=collections.defaultdict(C); solv=collections.defaultdict(lambda:[C(),C()])
print('%-46s %5s %5s | test p/r/f | maj  | solver-only | title | first~200tok | '%('benchmark','train','test'))
res=[]
for b in bs:
    subs=json.load(open(base+'/submissions/%s.json'%b['id']))['submissions']
    for s in subs:
        r=s.get('rejectionReason') or ''
        m=re.search(r'step "([^"]+)"',r)
        if m and 'review' in m.group(1).lower(): stepb[m.group(1)][b['name']]+=1
        if s['createdAt']>='2026-10-21':
            mm=re.search(r'^Model:[ \t]*(.+)$',s.get('note') or '',re.M); o=oc(s)
            if o: solv[s.get('solverUsername')][0][o]+=1; solv[s.get('solverUsername')][1][(mm.group(1).strip()[:28] if mm else 'none')]+=1
    rows=[(s['createdAt'],s['id'],oc(s),s.get('solverUsername') or '',title(s.get('note')),body(s.get('note'))[:800]) for s in subs if oc(s)]
    if len(rows)<1000: continue
    rows.sort(); k=len(rows)*80//100; tr,te=rows[:k],rows[k:]
    ytr=[r[2] for r in tr]; yte=[r[2] for r in te]
    if len(set(ytr))<3 or len(set(yte))<2: continue
    def fit(col,analyzer='word',ng=(1,2)):
        try:
            v=TfidfVectorizer(analyzer=analyzer,ngram_range=ng,min_df=2,max_features=50000,sublinear_tf=True)
            Xtr=v.fit_transform([r[col] or 'EMPTY' for r in tr]); Xte=v.transform([r[col] or 'EMPTY' for r in te])
            m=LogisticRegression(max_iter=300,class_weight='balanced',C=1.0).fit(Xtr,ytr)
            return balanced_accuracy_score(yte,m.predict(Xte))
        except Exception as e: return float('nan')
    cte=C(yte); nclass=len(set(yte))
    maj=1.0/nclass
    a_s=fit(3,'word',(1,1)); a_t=fit(4); a_b=fit(5)
    res.append((b['name'],len(tr),len(te),cte,maj,a_s,a_t,a_b))
    print('%-46s %5d %5d | %4d/%4d/%4d | %.2f |    %.2f     | %.2f  |   %.2f'%(b['name'][:46],len(tr),len(te),cte['promoted'],cte['rejected'],cte['failed'],maj,a_s,a_t,a_b)); sys.stdout.flush()
print('\nfailed-step names containing "review":'); 
for k,c in stepb.items(): print('  ',k,'->',c.most_common(3))
print('\nTOP 14 solvers by graded submissions since 2026-10-21: n | promoted% | failed% | main model lines')
for u,(o,m) in sorted(solv.items(),key=lambda kv:-sum(kv[1][0].values()))[:14]:
    t=sum(o.values()); print('  %-20s n=%5d prom=%4.1f%% fail=%4.1f%% | %s'%(u,t,100*o['promoted']/t,100*o['failed']/t,m.most_common(2)))
