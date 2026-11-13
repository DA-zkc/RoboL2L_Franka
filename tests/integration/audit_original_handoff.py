"""G1 bridge compatibility only. Never dispatches this unqualified fixture."""
import argparse
import json
from pathlib import Path


def main():
    p=argparse.ArgumentParser();p.add_argument('--runtime-config',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    cfg=json.loads(a.runtime_config.read_text());root=Path(cfg['output_root'])
    from runtime_plugins.setup_isolated_runtime import copy_workflow_support
    from acv.loop import BranchStore
    from player.context import read_campaign
    runtime=Path(cfg['aspire_root']);isolation=json.loads((runtime/'isolation-manifest.json').read_text())
    support=copy_workflow_support(isolation['source_root'],runtime)
    family=json.loads((root/'registration/family.json').read_text())
    run=root/'bridge-only-player-campaign';run.mkdir(exist_ok=True)
    settings=read_campaign(run);settings['dev_seeds']=[r['seed'] for r in family['seed_variants']]
    campaign=run/'campaign.json'
    if campaign.exists():assert json.loads(campaign.read_text())==settings
    else:campaign.write_text(json.dumps(settings,indent=2))
    ctx=dict(aspire_root=str(runtime),run_root=str(run),benchmark='libero-pro',suite=family['task']['suite'],
             task_id=0,gpu=str(cfg['gpu']))
    store=BranchStore(root/'bridge-only-acv-store')
    # Deliberately a nonexecuted compatibility contract, not runner model config.
    state=store.start('tg_g1_bridge_only',family,ctx,'BRIDGE_ONLY_NO_MODEL_CALL','high')
    again=store.start('tg_g1_bridge_only',family,ctx,'BRIDGE_ONLY_NO_MODEL_CALL','high')
    task=Path(state['rounds'][0]['baseline_handoff']['baseline_task'])
    result=dict(scope='bridge_compatibility_only_not_qualified_delivery',phase=state['phase'],
        start_retry_idempotent=state==again,dev_seeds=state['campaign']['dev_seeds'],
        player_started=(task/'player_events.jsonl').exists(),workflow_files_verified=len(support),
        baseline_handoff=state['rounds'][0]['baseline_handoff'])
    with a.output.open('x') as out:json.dump(result,out,indent=2)
    print(json.dumps(dict(phase=result['phase'],player_started=result['player_started'],
                          start_retry_idempotent=result['start_retry_idempotent'])))


if __name__=='__main__':main()
