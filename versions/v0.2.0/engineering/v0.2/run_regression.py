"""Researcher-authored engineering regression, not an autonomous learning run."""
import json
from pathlib import Path
import shutil
import time
from actor.cli import prepare, environment
from actor.runner import Runner
from actor.storage import read, write, digest

ROOT = Path(__file__).resolve().parents[2]
SOURCE = Path(__file__).resolve().parent
RUN = ROOT / 'runs/guard-v0.2.0-r1'

def main():
    prepare(ROOT / 'configs/smoke.json', RUN)
    for source in SOURCE.glob('*.py'):
        if source.name != Path(__file__).name:
            shutil.copy2(source, RUN / 'workspace/code' / source.name)
    write(RUN / 'engineering-protocol.json', {'purpose':'human-authored guard regression; no autonomous learning claim',
        'positive_seeds':[51,52], 'empty_grasp_seeds':[51,52], 'final_seeds':[51,52],
        'thresholds':{'min_points_each':100,'min_object_dz_m':.05,'min_hand_dz_m':.08,'max_delta_difference_m':.03},
        'source_hashes': {p.name:digest(p.read_bytes()) for p in SOURCE.glob('*.py')}})
    environment(read(RUN / 'config.json'))
    runner=Runner(RUN)
    runner.handle({'op':'learn','plan':'Engineering-only: two measured lifts, two real empty grasps, then freeze and validate the corrected full bowl program.','next':'Execute prespecified regression.'})
    receipts=[]
    try:
        for kind, program in [('positive','bowl_lift_only_v3.py'),('empty','empty_grasp_v1.py')]:
            for seed in [51,52]:
                key=f'{kind}_{seed}'
                r=runner.handle({'op':'run','id':key,'program':'code/'+program,'helpers':['code/lift_guard.py'],
                    'seed':seed,'start':'reset','max_ticks':1000,'billing':'normal','label':'execute',
                    'purpose':'Prespecified engineering regression: '+kind+'; not Actor autonomous trial.'})
                receipts.append(r)
                print(json.dumps({'id':key,'status':r['status'],'program_ok':r.get('program_ok'),'result':r.get('result'),'error':r.get('error'),'ticks':r['cost']['ticks']}),flush=True)
                runner.handle({'op':'learn','after':key,'observed':json.dumps(r.get('result')),
                    'evidence_refs':[f'receipts/{key}.json'],'next':'Continue the prespecified engineering checks.'})
                if r['status']=='environment_blocked':
                    return
        runner.handle({'op':'submit','program':'code/bowl_full_v3.py','helpers':['code/lift_guard.py'],
            'reason':'Frozen engineering correction separating uncropped target displacement from placement geometry. All positive and negative results retained.',
            'evidence_refs':[f"receipts/{r['id']}.json" for r in receipts], 'knowledge_review':[]})
        result=runner.handle({'op':'validate'})
        print(json.dumps({'validation_passed':result['passed'],'outcomes':[{k:r.get(k) for k in ['id','status','program_ok','task_success','result','error']} for r in result['receipts']]}),flush=True)
    finally:
        write(RUN/'engineering-final.json',{'state':runner.state,'budget':runner.budget.state,'ended_at':time.time()})
        if runner.backend: runner.backend.close()

if __name__=='__main__': main()
