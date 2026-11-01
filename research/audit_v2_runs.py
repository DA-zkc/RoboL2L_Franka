"""Researcher-only audit of completed runs; never an Actor input."""
from pathlib import Path
import json
import sys
import time
from actor.storage import read, digest, immutable, Journal
from actor.host import refresh


def audit(root):
    root=Path(root).resolve()
    Journal(root/'events.jsonl')
    manifest=read(root/'manifest.json')
    failures=[]
    for name,expected in manifest['source_hashes'].items():
        if digest(Path(name).read_bytes()) != expected:failures.append(name)
    for name,expected in manifest['snapshots'].items():
        if digest((root/name).read_bytes()) != expected:failures.append(name)
    for name,expected in manifest['inputs'].items():
        if digest((root/'workspace'/name).read_bytes()) != expected:failures.append(name)
    evidence_count=0
    for folder in (root/'workspace/evidence').iterdir():
        if not (folder/'manifest.json').exists():continue
        for name,expected in read(folder/'manifest.json')['files'].items():
            evidence_count+=1
            if digest((folder/name).read_bytes()) != expected:failures.append(str(folder/name))
    entries=[json.loads(line) for line in (root/'events.jsonl').read_text().splitlines()]
    attempts=[];previous=0
    for event in entries:
        if event['kind']=='attempt_after':
            r=event['receipt'];request=read(root/'attempts'/r['id']/'request.json')
            assert read(root/'workspace/receipts'/f"{r['id']}.json")==r
            actual=r['cost']['ticks']-previous;previous=r['cost']['ticks']
            result=r.get('result')
            attempts.append({k:r.get(k) for k in ['id','phase','status','program_ok','task_success','billing','label','seed','start','scene_epoch']}
                | {'ticks':actual,'purpose':request['purpose'],'knowledge_refs':request.get('knowledge_refs',[]),
                   'stage':result.get('stage') if isinstance(result,dict) else None,
                   'program_sha256':(r.get('program') or {}).get('sha256')})
    usage=refresh(root) if (root/'host.json').exists() else None
    budget=read(root/'budget.json');last_physical=max((e['timestamp'] for e in entries if e['kind']=='attempt_after'),default=budget['started_at'])
    final=read(root/'state.json')
    data={'actor_version':manifest['actor_version'],'status':final['status'],'integrity_ok':not failures,
        'failures':failures,'verified_evidence_files':evidence_count,'cost':{k:budget[k] for k in ['attempts','episodes','reset_requests','resets_completed','ticks','confirmed_ticks','uncertain_ticks','settle_ticks','probe_ticks','probe_episode_ids']},
        'settle_fraction':budget['settle_ticks']/max(1,budget['ticks']),'model_usage':usage['usage'] if usage else None,
        'seconds_to_last_physical_result':last_physical-budget['started_at'],'seconds_to_audit':time.time()-budget['started_at'],
        'attempts':attempts,'learning_updates':sum(e['kind']=='learning_update' for e in entries),
        'analysis_receipts':len(list((root/'analyses').glob('*/receipt.json'))),
        'pending_feedback':final['pending_feedback'], 'pending_reviews':[x['id'] for x in final['learning']['knowledge'] if x.get('pending_review')]}
    if (root/'validation.json').exists():
        v=read(root/'validation.json');data['validation']={'passed':v['passed'],'program_sha256':v['program_sha256'],
            'outcomes':[{k:r.get(k) for k in ['id','program_ok','task_success','status','result']} for r in v['receipts']]}
    immutable(root/'audit-v2.json',data)
    print(json.dumps({k:v for k,v in data.items() if k not in ['attempts','validation']},indent=2))

if __name__=='__main__':audit(sys.argv[1])
