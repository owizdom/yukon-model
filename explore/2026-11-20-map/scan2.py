import json,os,re,collections,statistics
base=os.path.expanduser('~/Desktop/code/yukon-model/data/raw/2026-11-20')
bs=json.load(open(base+'/benchmarks.json'))['benchmarks']
C=collections.Counter
def norm(r):
    if not r: return 'none'
    r=re.sub(r'https?://\S+','<url>',r); r=re.sub(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}','<id>',r); r=re.sub(r'\d[\d,\.]*','N',r); return r[:95]
fr=C(); rr=C(); openw=C(); dist=C(); distb=collections.defaultdict(C); fields=C(); rev=C(); solver_rej=collections.defaultdict(C)
knowing=C()
for b in bs:
    subs=json.load(open(base+'/submissions/%s.json'%b['id']))['submissions']
    subs.sort(key=lambda s:s['createdAt']); best=None; d=b.get('direction')
    for s in subs:
        st=s['status']
        for f in('judgment','evaluation','evaluationId','claimedScore','coauthors','officialMetrics'):
            if s.get(f) not in (None,[],{},''): fields[f]+=1
        if st=='failed': fr[norm(s.get('rejectionReason'))]+=1
        if st=='rejected': rr[norm(s.get('rejectionReason'))]+=1
        if st=='review': rev[b['name']]+=1
        note=s.get('note') or ''
        m=re.search(r'^Model:[ \t]*(.+)$',note,re.M)
        if m and s['createdAt']>='2026-10-21' and re.search(r'deepseek|kimi|qwen|glm|llama|mistral|minimax|gemma|nemotron|bonsai|hermes|z-ai|moonshot',m.group(1).lower()): openw[m.group(1).strip()[:60]]+=1
        osc=s.get('officialScore')
        if st=='rejected' and osc is not None and best not in (None,0) and b.get('mode')=='scalar' and 'did not improve' in (s.get('rejectionReason') or ''):
            gap=(osc-best)/abs(best) if d=='-' else (best-osc)/abs(best)   # positive = worse than frontier
            k='equal (0)' if gap==0 else 'better?!' if gap<0 else 'worse by <0.1%' if gap<0.001 else 'worse 0.1-1%' if gap<0.01 else 'worse 1-10%' if gap<0.1 else 'worse >10%'
            dist[k]+=1; distb[b['name']][k]+=1
        if st=='accepted' and s.get('promotionStatus')=='promoted' and osc is not None:
            best=osc if best is None else (min(best,osc) if d=='-' else max(best,osc))
print('FAILED reasons (top 18 of',sum(fr.values()),'):')
for k,v in fr.most_common(18): print('  %5d  %s'%(v,k))
print('\nREJECTED reasons (top 12 of',sum(rr.values()),'):')
for k,v in rr.most_common(12): print('  %5d  %s'%(v,k))
print('\nfields non-empty:',dict(fields))
print('review by benchmark:',rev.most_common(12))
print('\nOPEN-WEIGHT model lines since 2026-10-21 (top 25 of',sum(openw.values()),'):')
for k,v in openw.most_common(25): print('  %5d  %s'%(v,k))
tot=sum(dist.values()); print('\nREJECTED "ran, not better": distance of official score from the frontier at the time, all scalar benchmarks, n=',tot)
for k in ['better?!','equal (0)','worse by <0.1%','worse 0.1-1%','worse 1-10%','worse >10%']: print('  %6d %5.1f%%  %s'%(dist[k],100*dist[k]/tot,k))
print('\nper benchmark (n>=900 rejected-with-score): share within 1% of frontier | share worse >10%')
for n,c in sorted(distb.items(),key=lambda kv:-sum(kv[1].values())):
    t=sum(c.values())
    if t>=900: print('  %-50s n=%5d  within1%%=%4.1f%%  equal=%4.1f%%  >10%%=%4.1f%%'%(n,t,100*(c['worse by <0.1%']+c['worse 0.1-1%'])/t,100*c['equal (0)']/t,100*c['worse >10%']/t))
