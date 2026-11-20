import json,os,re,collections,statistics,sys,datetime as dt
base=os.path.expanduser('~/Desktop/code/yukon-model/data/raw/2026-11-20')
bs=json.load(open(base+'/benchmarks.json'))['benchmarks']
C=collections.Counter
def ts(s): return dt.datetime.strptime(s[:19],'%Y-%m-%dT%H:%M:%S') if s else None
def cat(reason,status):
    r=(reason or '').lower()
    if status=='rejected':
        if r.startswith('claimed score'): return 'rej: claimed score not better (prefilter, no run)'
        if 'did not improve' in r or 'not improve' in r or 'dominated' in r or 'not better' in r: return 'rej: ran, score not better'
        if r.startswith('submission rejected') : return 'rej: archive/admission check'
        return 'rej: other'
    if status=='failed':
        if 'benchmark command failed' in r or 'step "benchmark"' in r: return 'fail: benchmark step'
        if 'step "setup"' in r or 'setup' in r: return 'fail: setup step'
        if 'cancel' in r or 'timed out' in r or 'timeout' in r: return 'fail: cancelled/timeout'
        if 'push' in r or 'too many requests' in r or 'restart' in r or 'transition' in r or 'startup_failure' in r: return 'fail: platform/infra'
        return 'fail: other'
    return status
def fam(m):
    if not m: return 'none'
    x=m.lower()
    out=[]
    for k,pat in [('claude','claude|opus|sonnet|fable|haiku'),('gpt','gpt|codex|o3|o4|openai|astra|sol\\b'),('gemini','gemini'),('grok','grok|xai'),('open-weight','deepseek|kimi|qwen|glm|llama|mistral|minimax|gemma|nemotron|bonsai|hermes|z-ai|moonshot')]:
        if re.search(pat,x): out.append(k)
    return '+'.join(out) if out else 'other'
G=dict(status=C(),cat=C(),fam=C(),openw=0,n=0,note_bytes=0,notes=0,val_secs=collections.defaultdict(float),val_n=C())
per=[]; solver_tot=C(); day=C(); claim=C(); leak=C(); titles=[]; rawstatus=C()
recent_cut='2026-10-21'
for b in bs:
    subs=json.load(open(base+'/submissions/%s.json'%b['id']))['submissions']
    if not subs: continue
    st=C(); cc=C(); nb=[]; lat=[]
    subs.sort(key=lambda s:s['createdAt'])
    best=None; d=b.get('direction')
    for s in subs:
        status=s['status']; rawstatus[(status,s.get('promotionStatus'))]+=1
        st[status]+=1; c=cat(s.get('rejectionReason'),status); cc[c]+=1; G['cat'][c]+=1
        G['n']+=1; solver_tot[s.get('solverUsername')]+=1; day[s['createdAt'][:10]]+=1
        note=s.get('note') or ''
        if note: nb.append(len(note.encode())); G['note_bytes']+=len(note.encode()); G['notes']+=1
        m=re.search(r'^Model:[ \t]*(.+)$',note,re.M); f=fam(m.group(1) if m else None)
        if s['createdAt']>=recent_cut: G['fam'][f]+=1
        # validation latency
        end=s.get('scorePublishedAt') or (s.get('updatedAt') if status=='failed' else None)
        if end and status in('accepted','rejected','failed') and not c.startswith('rej: claimed') and not c.startswith('rej: archive'):
            sec=(ts(end)-ts(s['createdAt'])).total_seconds()
            if 0<sec<6*3600: lat.append(sec); G['val_secs'][status]+=sec; G['val_n'][status]+=1
        # claimed vs frontier vs outcome
        cs=s.get('claimedScore'); osc=s.get('officialScore')
        if cs is not None and best is not None and status in('accepted','rejected') and osc is not None and b.get('mode')=='scalar':
            better=(cs<best) if d=='-' else (cs>best)
            claim[('claimed better' if better else 'claimed not better', status)]+=1
        # note leak probe: does note state the official outcome word?
        if note and status in('accepted','rejected','failed'):
            low=note.lower()
            said_rej=bool(re.search(r'\b(was|got|been) rejected\b|official(ly)? rejected',low)); said_pro=bool(re.search(r'\b(was|got|been) promoted\b',low))
            leak[(status,'says-rejected' if said_rej else ('says-promoted' if said_pro else 'neither'))]+=1
            if cs is not None and osc is not None and cs!=osc:
                def digs(v):
                    v=int(v) if float(v).is_integer() else v
                    return str(v), '{:,}'.format(v) if isinstance(v,int) else str(v)
                o=any(x in note for x in digs(osc)); cl=any(x in note for x in digs(cs))
                leak[('score-in-note', 'official' if o and not cl else 'claimed' if cl and not o else 'both' if o and cl else 'neither')]+=1
        if status=='accepted' and s.get('promotionStatus')=='promoted' and osc is not None:
            best=osc if best is None else (min(best,osc) if d=='-' else max(best,osc))
        if note and len(titles)<200000:
            h=re.search(r'^#\s+(.+)$',note,re.M)
            if h: titles.append(len(h.group(1)))
    G['status']+=st
    per.append((len(subs),b['name'],b['status'],b.get('promotionMode'),b.get('mode'),b.get('claimedScoreEnabled'),dict(st),statistics.median(nb) if nb else 0,statistics.median(lat)/60 if lat else None,sum(lat)/3600,len(set(s.get('solverUsername') for s in subs))))
print('TOTAL submissions',G['n'],'benchmarks with submissions',len(per),'solvers',len(solver_tot))
print('raw status x promotion:',rawstatus.most_common())
print('\nOUTCOME CATEGORIES (all benchmarks):')
for k,v in G['cat'].most_common(): print('  %6d %5.1f%%  %s'%(v,100*v/G['n'],k))
print('\nVALIDATION RUNS that reached the runner: count and hours by status')
for k in G['val_n']: print('  ',k,G['val_n'][k],'runs',round(G['val_secs'][k]/3600),'hours, mean',round(G['val_secs'][k]/G['val_n'][k]/60,1),'min')
print('\nNOTES: with note',G['notes'],'total MiB',round(G['note_bytes']/1048576,1),'mean KiB',round(G['note_bytes']/max(G['notes'],1)/1024,1))
print('H1 title chars median',statistics.median(titles) if titles else None,'p90',sorted(titles)[int(len(titles)*.9)] if titles else None,'notes with an H1',len(titles))
print('\nSUBMISSIONS PER DAY last 14 days:',[(d,day[d]) for d in sorted(day)[-14:]])
print('top solvers by count:',solver_tot.most_common(10),'| top10 share',round(100*sum(v for _,v in solver_tot.most_common(10))/G['n'],1))
print('\nMODEL FAMILY on notes, submissions since',recent_cut,':'); tot=sum(G['fam'].values())
for k,v in G['fam'].most_common(): print('  %6d %5.1f%% %s'%(v,100*v/tot,k))
print('\nCLAIMED vs OUTCOME (scalar benchmarks, rows with claimed+official score and a known frontier):',dict(claim))
print('\nNOTE LEAK PROBE:',sorted(leak.items(),key=lambda kv:str(kv[0])))
print('\nPER BENCHMARK (>=300 subs): n | name | status | promo | mode | claimEnabled | solvers | median note KiB | median validation min | runner hours | statuses')
for r in sorted(per,reverse=True):
    if r[0]>=300: print('%5d | %-52s | %-6s | %-9s | %-6s | %-5s | %3d | %5.1f | %s | %5.0f | %s'%(r[0],r[1],r[2],r[3],r[4],r[5],r[10],r[7]/1024,('%.0f'%r[8]) if r[8] else 'n/a',r[9],r[6]))
