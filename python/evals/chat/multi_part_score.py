"""Score multi-part runs from the tool-call log. Run from python/evals/chat: files results/<variant>_<mode>.jsonl
(mode = general or doc), made by agent_eval.py --questions data/multi_part_*.json --out <variant>_<mode>.jsonl."""
import json,sys,statistics
def load(f):
    try: return [json.loads(l) for l in open('results/'+f)]
    except FileNotFoundError: return []
def parts_of(setf): return {q['id']:q for q in json.load(open(setf))}
def covered(part,tools):
    for t in tools:
        for d,pg in zip(t.get('docs',[]),t.get('pages',[])):
            if part['docs'] and d not in part['docs']: continue
            if part['pages']:
                a=pg[0]; b=pg[1] or pg[0]
                if not any(a<=p<=b for p in part['pages']): continue
            return True
    return False
def doconly(part,tools):
    return any((not part['docs'] or d in part['docs']) for t in tools for d in t.get('docs',[]))
def score(var,mode,setf):
    S=parts_of(setf); rows=load(f'{var}_{mode}.jsonl'); out={}
    allp=cov=docs_ok=0; q_all=0; n=0; calls=[]; fw=[]; cost=0; nosearch=0; per={}
    for r in rows:
        q=S[r['id']]; tools=r['tools']; n+=1
        fw.append(r['first_word_s']); cost+=r['cost_usd']; calls.append(len([t for t in tools if t['name'].startswith('search')]))
        if not q['parts']:
            ok=len(tools)>0; nosearch+= (not ok); per[r['id']]=('searched' if ok else 'NO SEARCH'); continue
        c=[covered(p,tools) for p in q['parts']]; d=[doconly(p,tools) for p in q['parts']]
        allp+=len(c); cov+=sum(c); docs_ok+=sum(d); q_all+=all(c); per[r['id']]=''.join('Y' if x else 'n' for x in c)
    nq=sum(1 for r in rows if S[r['id']]['parts'])
    return dict(n=n,parts=allp,part_cov=cov,part_docs=docs_ok,q_full=q_all,nq=nq,nosearch=nosearch,median_first=round(statistics.median(fw),2) if fw else None,
                median_calls=statistics.median(calls) if calls else None,cost=round(cost,3),per=per)
if __name__=='__main__':
    for mode,setf in (('general','data/multi_part_general.json'),('doc','data/multi_part_doc.json')):
        print('=====',mode)
        for var in('base','v2','v3','v4','v5'):
            s=score(var,mode,setf)
            if not s['n']: continue
            print(var,{k:v for k,v in s.items() if k!='per'})
            print('   ',s['per'])
