import json,os,re,collections,random
base=os.path.expanduser('~/Desktop/code/yukon-model/data/raw/2026-11-20')
bs=json.load(open(base+'/benchmarks.json'))['benchmarks']
OW=r'deepseek|kimi|qwen|glm|llama|mistral|minimax|gemma|nemotron|hermes'
FR=r'claude|opus|sonnet|fable|gpt|codex|gemini|grok'
hits=[]; n_mixed=0; solv=collections.Counter(); kw=collections.Counter()
ROLE={'review/critique/verify':r'review|critic|critique|verif|audit|second opinion|cross-check|sanity',
      'search/sweep/enumerate':r'sweep|search|enumerat|brute|grid|scan|explor|candidates?',
      'write code/implement':r'implement|wrote|write|patch|edit|refactor|generat\w* (the )?code|coding',
      'summarize/read notes':r'summar|digest|read (the )?notes|triage|literature',
      'draft note':r'draft\w* (the |this )?(note|write-?up)|wrote (the |this )?note',
      'sub-agent/worker':r'sub-?agent|worker|delegat|parallel|swarm|fan-?out',
      'plan/idea':r'plan|idea|hypothes|brainstorm|propos'}
for b in bs:
    for s in json.load(open(base+'/submissions/%s.json'%b['id']))['submissions']:
        note=s.get('note') or ''
        m=re.search(r'^Model:[ \t]*(.+)$',note,re.M)
        if not m: continue
        ml=m.group(1).lower()
        if re.search(OW,ml) and re.search(FR,ml):
            n_mixed+=1; solv[s.get('solverUsername')]+=1
            sents=re.split(r'(?<=[.!?\n])\s+',note)
            mine=[x.strip() for x in sents if re.search(OW,x.lower()) and 40<len(x)<400 and not x.startswith(('Model:','Harness:'))]
            for x in mine:
                for k,p in ROLE.items():
                    if re.search(p,x.lower()): kw[k]+=1
            if mine: hits.append((b['name'],s.get('solverUsername'),s['status'],mine[:3]))
print('submissions whose Model line names both a frontier and an open-weight model:',n_mixed,'| by solver:',solv.most_common(12))
print('notes with at least one sentence about the open model:',len(hits))
print('role keywords in those sentences:',kw.most_common())
random.seed(7); seen=set(); shown=0
random.shuffle(hits)
for bn,u,st,mine in hits:
    if (u,mine[0][:50]) in seen or solv[u] and sum(1 for h in seen if h[0]==u)>=4: continue
    seen.add((u,mine[0][:50])); shown+=1
    print('\n[%s | %s | %s]'%(bn,u,st))
    for x in mine[:2]: print('   -',x[:380].replace('\n',' '))
    if shown>=26: break
