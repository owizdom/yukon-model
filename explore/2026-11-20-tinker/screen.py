# "Is this change a contender?" probes: label reframing, dense encoding, stream context, online refits, and a usefulness operating point.
import pickle,sys,glob,os,collections,datetime as dt,warnings
warnings.filterwarnings('ignore')
import numpy as np
from scipy.sparse import hstack,csr_matrix
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import balanced_accuracy_score
C=collections.Counter
def ts(s): return dt.datetime.strptime(s[:19],'%Y-%m-%dT%H:%M:%S')
def ctx(data):
    # per row: what was knowable 3 hours earlier about this solver and the board
    out=[]; hist=[]  # (time, solver, lab)
    for x in data:
        t=ts(x['t']); cut=t-dt.timedelta(hours=3)
        prev=[h for h in hist if h[0]<=cut]
        mine=[h for h in prev if h[1]==x['solver']][-20:]
        board=prev[-50:]
        def rate(L,k): return (sum(1 for h in L if h[2]==k)+0.5)/(len(L)+2)
        out.append([np.log1p(len(mine)),rate(mine,'wins'),rate(mine,'near'),rate(mine,'far'),rate(mine,'breaks'),rate(board,'wins'),rate(board,'far'),rate(board,'breaks'),np.log1p(x['files'] or 0),np.log1p(x['bytes'] or 0)])
        hist.append((t,x['solver'],x['lab']))
    return np.array(out)
def fit_predict(Xtr,ytr,Xte):
    m=LogisticRegression(max_iter=600,class_weight='balanced').fit(Xtr,ytr); return m,m.predict(Xte)
def vec(tr,te):
    v=TfidfVectorizer(token_pattern=r'[A-Za-z_][A-Za-z_0-9]+|[^\sA-Za-z0-9]',ngram_range=(1,2),min_df=2,max_features=60000,sublinear_tf=True)
    return v.fit_transform(tr),v.transform(te)
print('%-34s test C/B  | 4-class (chance .25): raw dense | contender-vs-bad (chance .50): raw  dense  ctx-only  dense+ctx | online dense+ctx | keep 95%% of contenders -> bad ones caught'%'benchmark')
for f in sorted(glob.glob(sys.argv[1]+'/*.pkl')):
    data=pickle.load(open(f,'rb')); name=os.path.basename(f)[:-4].replace('__','/')
    n=len(data); k=n*80//100
    y4=np.array([x['lab'] for x in data]); yb=np.array(['contender' if x['lab'] in('wins','near') else 'bad' for x in data])
    raw=[x['u3'][:900] for x in data]; den=[x['dense'][:900] for x in data]; cx=ctx(data)
    mu,sd=cx[:k].mean(0),cx[:k].std(0)+1e-9; cxs=csr_matrix((cx-mu)/sd)
    Rtr,Rte=vec(raw[:k],raw[k:]); Dtr,Dte=vec(den[:k],den[k:])
    a4r=balanced_accuracy_score(y4[k:],fit_predict(Rtr,y4[:k],Rte)[1]); a4d=balanced_accuracy_score(y4[k:],fit_predict(Dtr,y4[:k],Dte)[1])
    if len(set(yb[k:]))<2: print(name,'one class in test'); continue
    br=balanced_accuracy_score(yb[k:],fit_predict(Rtr,yb[:k],Rte)[1]); bd=balanced_accuracy_score(yb[k:],fit_predict(Dtr,yb[:k],Dte)[1])
    bc=balanced_accuracy_score(yb[k:],fit_predict(cxs[:k],yb[:k],cxs[k:])[1])
    Atr=hstack([Dtr,cxs[:k]]).tocsr(); Ate=hstack([Dte,cxs[k:]]).tocsr()
    m,pred=fit_predict(Atr,yb[:k],Ate); ba=balanced_accuracy_score(yb[k:],pred)
    # usefulness: threshold on P(bad) that still passes 95% of true contenders in the test window
    pb=m.predict_proba(Ate)[:,list(m.classes_).index('bad')]; cont=pb[yb[k:]=='contender']; bad=pb[yb[k:]=='bad']
    thr=np.quantile(cont,0.95) if len(cont) else 1.0; caught=(bad>thr).mean() if len(bad) else float('nan')
    # online: refit on everything seen so far every 5% of the test window
    preds=[]; stepn=max(1,(n-k)//20)
    for s in range(k,n,stepn):
        e=min(n,s+stepn); v=TfidfVectorizer(token_pattern=r'[A-Za-z_][A-Za-z_0-9]+|[^\sA-Za-z0-9]',ngram_range=(1,2),min_df=2,max_features=60000,sublinear_tf=True)
        Xa=v.fit_transform(den[:s]); Xb=v.transform(den[s:e]); mu2,sd2=cx[:s].mean(0),cx[:s].std(0)+1e-9
        if len(set(yb[:s]))<2: preds+=['bad']*(e-s); continue
        preds+=list(fit_predict(hstack([Xa,csr_matrix((cx[:s]-mu2)/sd2)]).tocsr(),yb[:s],hstack([Xb,csr_matrix((cx[s:e]-mu2)/sd2)]).tocsr())[1])
    bo=balanced_accuracy_score(yb[k:],preds)
    ct=C(yb[k:])
    print('%-34s %4d/%4d |        %.2f  %.2f          |              %.2f  %.2f   %.2f      %.2f      |      %.2f        | %.0f%% of %d'%(name[:34],ct['contender'],ct['bad'],a4r,a4d,br,bd,bc,ba,bo,100*caught,len(bad))); sys.stdout.flush()
