"""Prepare the unchanged original loop handoff; runner acknowledgement is separate."""
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from task_proposer.artifacts import read_ref, file_ref, seal, publish
from task_proposer.contracts import require, validate_document
from .freeze import FrozenTask


@dataclass(frozen=True)
class DeliveryEnvelope:
    frozen: FrozenTask
    document: dict
    runner_ref: dict

    def revalidate(self):
        facts=self.frozen.revalidate();doc=self.document
        validate_document('delivery_v1',doc)
        branch='tg_'+hashlib.sha256(facts['task_id'].encode()).hexdigest()[:32]
        require(doc['branch_id']==doc['delivery_id']==branch,'delivery branch identity changed')
        task=facts['family']['task']
        require(doc['benchmark']==task['benchmark'] and doc['suite']==task['suite'] and doc['task_index']==task['task_id'] and doc['semantic_family']==facts['config']['definition']['family'],'delivery task mapping changed')
        index=read_ref(self.frozen.index_ref,self.frozen.artifact_root)
        require(doc['task_id']==facts['task_id'] and doc['build_manifest']==index['build_manifest'] and doc['registered_family']==index['registered_family'] and doc['seed_manifest']==index['seed_manifest'],'delivery bundle changed')
        runner=read_ref(self.runner_ref,self.frozen.artifact_root)
        require(runner['frozen_task']==self.frozen.index_ref,'runner frozen task mismatch')
        context=read_ref(doc['context'],self.frozen.artifact_root);campaign=read_ref(doc['campaign'])
        require(context==runner['context'] and campaign==runner['campaign'],'delivery runner settings changed')
        require(campaign['dev_seeds']==facts['seeds'],'development seed mismatch')
        require(doc['campaign']['path']==str(Path(context['run_root'])/'campaign.json'),'campaign run root mismatch')
        require({k:context[k] for k in ('benchmark','suite','task_id')}==facts['family']['task'],'original task identity mismatch')
        return doc


def prepare_delivery(frozen,runner_config):
    require(isinstance(frozen,FrozenTask),'verified FrozenTask required')
    facts=frozen.revalidate();root=frozen.artifact_root;index=read_ref(frozen.index_ref,root)
    task_id=facts['task_id'];branch='tg_'+hashlib.sha256(task_id.encode()).hexdigest()[:32]
    run=Path(runner_config['run_root']).expanduser().resolve()/branch
    source=Path(runner_config['campaign_path']).expanduser().resolve(strict=True)
    require(not source.is_relative_to(run),'source campaign cannot be delivery campaign')
    source_ref=file_ref(source);campaign=read_ref(source_ref)
    require(isinstance(campaign,dict),'explicit runner campaign required')
    # Preserve even runner settings unknown to this adapter.
    campaign=dict(campaign,dev_seeds=facts['seeds'])
    require(not set(campaign['dev_seeds'])&set(campaign['unseen_seeds']),'frozen dev seeds overlap unseen seeds')
    context=dict(aspire_root=str(Path(runner_config['aspire_root']).expanduser().resolve()),run_root=str(run),**facts['family']['task'],gpu=str(runner_config['gpu']))
    settings={k:runner_config[k] for k in ('model','effort')}
    settings['fixed_rounds']=runner_config.get('fixed_rounds')
    runner=dict(frozen_task=frozen.index_ref,source_campaign=source_ref,context=context,campaign=campaign,settings=settings)
    runner_ref=seal(root,runner)
    # Every retry compares the frozen settings before touching the original store.
    publish(run/'delivery-settings.json',json.dumps(runner,sort_keys=True,allow_nan=False).encode())
    publish(run/'campaign.json',json.dumps(campaign,sort_keys=True,allow_nan=False).encode())
    task=facts['family']['task']
    doc=dict(schema_version='delivery_v1',example_only=False,delivery_id=branch,task_id=task_id,semantic_family=facts['config']['definition']['family'],branch_id=branch,benchmark=task['benchmark'],suite=task['suite'],task_index=task['task_id'],registered_family=index['registered_family'],seed_manifest=index['seed_manifest'],context=seal(root,context),campaign=file_ref(run/'campaign.json'),build_manifest=index['build_manifest'],status='ready',receipt=None)
    result=DeliveryEnvelope(frozen,doc,runner_ref);result.revalidate();return result


def start_or_reconcile(delivery,original_store):
    require(isinstance(delivery,DeliveryEnvelope),'verified delivery envelope required')
    doc=delivery.revalidate();runner=read_ref(delivery.runner_ref,delivery.frozen.artifact_root)
    facts=delivery.frozen.revalidate();settings=runner['settings']
    # start itself verifies exact input equality on existing branches, including
    # after a crash between the original transaction commit and our receipt.
    state=original_store.start(doc['branch_id'],facts['family'],runner['context'],settings['model'],settings['effort'],fixed_rounds=settings['fixed_rounds'])
    original_store.status(doc['branch_id'])
    receipt=seal(delivery.frozen.artifact_root,dict(schema_version='original_handoff_receipt_v1',delivery_id=doc['delivery_id'],branch_id=doc['branch_id'],frozen_task=delivery.frozen.index_ref,runner=delivery.runner_ref,phase='baseline',baseline_handoff=state['rounds'][0]['baseline_handoff']))
    return dict(status='awaiting_runner',delivery_id=doc['delivery_id'],branch_id=doc['branch_id'],receipt=receipt)
