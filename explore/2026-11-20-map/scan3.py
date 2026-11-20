import json,os,re,collections,statistics
base=os.path.expanduser('~/Desktop/code/yukon-model/data/raw/2026-11-20')
bs=json.load(open(base+'/benchmarks.json'))['benchmarks']
C=collections.Counter
jb=C(); jv=collections.defaultdict(C); shown=0; ekeys=C(); jkeys=C(); jsz=[]; famout=collections.defaultdict(C); owb=C(); evalmeta=C()
def fam(m):
    x=(m or '').lower()
    if not x: return 'none'
    o=bool(re.search(r'deepseek|kimi|qwen|glm|llama|mistral|minimax|gemma|nemotron|hermes|z-ai|moonshot',x)); c=bool(re.search(r'claude|opus|sonnet|fable|haiku',x)); g=bool(re.search(r'gpt|codex|openai|astra',x))
    if o and not c and not g: return 'open-weight only'
    if c and not o and not g: return 'claude only'
    if g and not o and not c: return 'gpt only'
    if o: return 'mixed incl open-weight'
    return 'other/mixed'
for b in bs:
    subs=json.load(open(base+'/submissions/%s.json'%b['id']))['submissions']
    for s in subs:
        j=s.get('judgment'); e=s.get('evaluation')
        if j:
            jb[b['name']]+=1
            if isinstance(j,dict):
                jkeys.update(j.keys())
                v=j.get('verdict') or j.get('status') or j.get('decision') or j.get('outcome')
                jv[b['name']][(str(v)[:40], s['status'])]+=1
                jsz.append(len(json.dumps(j)))
            else: jv[b['name']][(str(j)[:40],s['status'])]+=1
            if shown<2:
                shown+=1; print('SAMPLE judgment from',b['name'],'status',s['status'],':',json.dumps(j)[:1500]); print('SAMPLE evaluation:',json.dumps(e)[:900]); print()
        if isinstance(e,dict):
            ekeys.update(e.keys())
            for k in('model','judgeModel','provider','kind','type','name','status'):
                if k in e: evalmeta[(k,str(e[k])[:50])]+=1
        if s['createdAt']>='2026-10-21' and s['status'] in('accepted','rejected','failed'):
            m=re.search(r'^Model:[ \t]*(.+)$',s.get('note') or '',re.M); f=fam(m.group(1) if m else None)
            oc='promoted' if (s['status']=='accepted' and s.get('promotionStatus')=='promoted') else s['status']
            famout[f][oc]+=1
            if f=='open-weight only': owb[b['name']]+=1
print('judgment by benchmark:',jb.most_common(20))
print('judgment keys:',jkeys.most_common(20)); print('evaluation keys:',ekeys.most_common(25)); print('evaluation meta:',evalmeta.most_common(20))
print('judgment json size median',statistics.median(jsz) if jsz else None)
for n,c in list(jv.items())[:8]: print(' ',n,c.most_common(8))
print('\nOUTCOME BY MODEL FAMILY, graded submissions since 2026-10-21:')
for f,c in sorted(famout.items(),key=lambda kv:-sum(kv[1].values())):
    t=sum(c.values()); print('  %-24s n=%6d promoted=%5.1f%% rejected=%5.1f%% failed=%5.1f%%'%(f,t,100*c['promoted']/t,100*c['rejected']/t,100*c['failed']/t))
print('open-weight-only submissions by benchmark:',owb.most_common(14))
