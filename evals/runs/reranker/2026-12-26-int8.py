import json,re,random,math,subprocess,urllib.request,statistics as st,sys
from pathlib import Path
R=str(Path(__file__).resolve().parents[3])+'/'
rows=json.loads(subprocess.run(['docker','exec','assay-postgres-1','psql','-U','assay_owner','-d','assay','-Atc',"select json_agg(x) from (select distinct on (c.document_id,c.version,c.text) d.external_id doc,c.version v,c.context||E'\\n'||c.text as t from chunks c join documents d using(org_id,document_id) where c.org_id='01a2b03f-60cf-71ee-8836-132ea556b5ae') x"],capture_output=True,text=True).stdout)
newest={}
for r in rows: newest[r['doc']]=max(newest.get(r['doc'],'0'),r['v'])
W=lambda s:re.findall(r'[a-z0-9]+',s.lower()); df={}
for r in rows:
    for w in set(W(r['t'])): df[w]=df.get(w,0)+1
def row(q):
    q=q.strip(); return ' | '.join(c.strip() for c in q[1:-1].split('|')) if q[:1]=='|'==q[-1:] and '\n' not in q else q
Q=[json.loads(l) for l in open(R+'fixtures/halden-rail/hr-policy/questions.dev.jsonl')]; random.Random(7).shuffle(Q)
tests=[]
for q in Q:
    if not q['evidence']: continue
    ver={e['doc_id']:str(e['version']) for e in q['evidence']}
    pool=[r for r in rows if r['v']==ver.get(r['doc'],newest[r['doc']])]
    gold=[i for i,r in enumerate(pool) if any(e['doc_id']==r['doc'] and row(e['quote']) in r['t'] for e in q['evidence'])]
    if not gold: continue
    ws=set(W(q['text'])); s=lambda r:sum(math.log(1+len(rows)/df[w]) for w in ws if w in df and w in W(r['t']))
    order=sorted(range(len(pool)),key=lambda i:-s(pool[i]))[:40]; order=list(dict.fromkeys(gold+order))[:40]; random.Random(1).shuffle(order)
    tests.append((q['text'],[pool[i]['t'] for i in order],{order.index(g) for g in gold}))
    if len(tests)==100: break
def go(url,q,T):
    r=urllib.request.Request(url+'/rerank',json.dumps({'query':q,'texts':T,'truncate':True,'raw_scores':True}).encode(),{'Content-Type':'application/json'})
    return [x['index'] for x in sorted(json.load(urllib.request.urlopen(r,timeout=60)),key=lambda x:-x['score'])]
res={'full':[],'int8':[]}
for q,T,g in tests:
    for n,u in (('full','http://127.0.0.1:58080'),('int8','http://127.0.0.1:58081')):
        o=go(u,q,T); res[n].append((min(o.index(x) for x in g)+1, sum(x in g for x in o[:8])/len(g)))
for n,L in res.items(): print(n,len(L),'MRR',round(st.mean(1/a for a,_ in L),3),'first right',sum(a==1 for a,_ in L),'recall@8',round(st.mean(b for _,b in L),3))
d=[b[1]-a[1] for a,b in zip(res['full'],res['int8'])]; print('recall@8 int8 better/worse',sum(x>0 for x in d),sum(x<0 for x in d)); d=[1/b[0]-1/a[0] for a,b in zip(res['full'],res['int8'])]; print('rank better/worse',sum(x>0 for x in d),sum(x<0 for x in d))
