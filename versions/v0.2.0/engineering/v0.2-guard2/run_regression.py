"""Revised engineering guard; inherit costs from r1 instead of adding budget."""
from pathlib import Path
import shutil
import json
import time
from actor.cli import prepare, environment
from actor.runner import Runner
from actor.storage import read, write, digest

ROOT=Path(__file__).resolve().parents[2]
SOURCE=Path(__file__).resolve().parent
PREVIOUS=ROOT/'runs/guard-v0.2.0-r1'
RUN=ROOT/'runs/guard-v0.2.0-r2'

def main():
    assert (PREVIOUS/'engineering-final.json').exists()
    prepare(ROOT/'configs/smoke.json',RUN)
    for p in SOURCE.glob('*.py'):
        if p.name not in ('run_regression.py','replay.py'):
            shutil.copy2(p,RUN/'workspace/code'/p.name)
    prior=read(PREVIOUS/'budget.json')
    assert prior['active'] is None and prior['episodes']==6
    # Keep the series clock, all prior attempts/ticks/resets, and two remaining episodes.
    prior['episode']['valid']=False
    write(RUN/'budget.json',prior)
    write(RUN/'budget-carryover.json',{'source':str(PREVIOUS/'budget.json'),'source_sha256':digest((PREVIOUS/'budget.json').read_bytes()),'counters':prior})
    write(RUN/'engineering-protocol.json',{'purpose':'engineering guard v4, not Actor learning',
        'revision':'one uniquely confident target (score >=0.5), same raw RGB-D displacement criteria',
        'remaining_physical_plan':'two frozen full validations only; no extra learning episodes',
        'replay':read(ROOT/'reports/guard-v0.2-replay.json'),
        'source_hashes':{p.name:digest(p.read_bytes()) for p in SOURCE.glob('*.py')}})
    environment(read(RUN/'config.json'));runner=Runner(RUN)
    runner.handle({'op':'learn','plan':'Engineering continuation with inherited budget: corrected candidate quality gate, raw-evidence replay, then two frozen full validations.','next':'Lock the revised guard program.'})
    try:
        runner.handle({'op':'submit','program':'code/bowl_full_v4.py','helpers':['code/lift_guard.py'],
            'reason':'Researcher-engineering revision based on preserved real sensor replay. Candidate quality threshold is explicit and independent of lift height. Prior unknown runs are retained.', 'knowledge_review':[]})
        result=runner.handle({'op':'validate'})
        print(json.dumps({'passed':result['passed'],'outcomes':[{k:r.get(k) for k in ['id','status','program_ok','task_success','result','error']} for r in result['receipts']]}),flush=True)
    finally:
        write(RUN/'engineering-final.json',{'state':runner.state,'budget':runner.budget.state,'ended_at':time.time()})
        if runner.backend:runner.backend.close()

if __name__=='__main__':main()
