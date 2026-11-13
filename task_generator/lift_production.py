"""Fresh private-production F01 receipt decoder using calibrated measurement math.

A separate run type binds a new production build and current candidate seeds.
The disabled source caps describe collection, not admission. Enabled policy is
checked independently; this decoder never changes a mode, threshold or profile.
"""
import importlib.util
from pathlib import Path
from types import FunctionType
from task_proposer.artifacts import read_ref,file_ref
from task_proposer.contracts import require
from .lift_verifier import LiftReportProducer,GLOBAL_CHECKS,SEED_CHECKS,register,_check,_measurement,combine_checks,evaluate_seed,validate_evaluation
from .lift_worker import verify_helpers,production_subject
from .lift_measurements import SPEC_CAPS


def require_production_descriptor(value):
    require(value.get('schema_version')=='native_task_v2' and value.get('calibration_only') is False and value.get('mode') in (None,'production'),'actual production native descriptor required')
    return value


def validate_production_model(profile,actual_hash):
    expected=profile.get('native_model_fields_sha256')
    require(isinstance(expected,str) and len(expected)==64 and all(c in '0123456789abcdef' for c in expected) and actual_hash==expected,'actual production model lies outside the exact calibrated41-field model scope')
    return actual_hash


def verify_selected_entries(seed_evidence,candidate_results,*,tool):
    require(len(seed_evidence)==len({r['seed'] for r in seed_evidence})==15,'fifteen distinct final registered entries required')
    comparisons=[]
    for row in seed_evidence:
        measured=candidate_results[row['seed']]
        actual=read_ref(measured['entry_snapshot']);registered=read_ref(row['initial_state'])
        require(actual['seed']==registered['seed']==row['seed'],'candidate/final native entry seed changed')
        comparisons.append(tool.verify_reopen(actual,registered))
    return comparisons


class ProductionReportProducer(LiftReportProducer):
    def __init__(self,run_binding_ref,artifact_root):
        self.run_ref=run_binding_ref;self.root=Path(artifact_root).resolve();self.run=read_ref(run_binding_ref,self.root)
        require(self.run.get('schema_version')=='private_lift_production_run_v1' and self.run.get('qualified') is False,'explicit private production run required; calibration artifacts cannot promote')
        self.policy=read_ref(self.run['policy'],self.root);self.profile=read_ref(self.policy['profile'],self.root)
        calibration=read_ref(self.policy['calibration'],self.root);evaluation=read_ref(self.policy['evaluation'],self.root)
        require(self.profile.get('enabled') is True and calibration['status']=='pass' and calibration['profile_sha256']==self.policy['profile']['sha256'] and calibration['profile_ref']==self.profile['id'],'enabled exact calibrated production policy required')
        require(self.profile['physics']==evaluation and self.profile['evaluation_profile']==self.policy['evaluation'] and self.profile['stability_caps']==SPEC_CAPS,'production numeric evaluation/stability policy changed')
        require(self.profile['required_checks']==dict(global_checks=list(GLOBAL_CHECKS),seed_checks=list(SEED_CHECKS)),'unsupported or incomplete production check coverage')
        self.cap_profile=read_ref(self.run['profile'],self.root)
        require(self.run['profile']==self.policy['caps'] and self.cap_profile.get('enabled') is False and self.cap_profile.get('stage')=='calibration_caps_not_production_thresholds','explicit disabled collection caps remain distinct from enabled thresholds')
        closure=verify_helpers(read_ref(self.policy['helpers'],self.root))
        require(self.run['helpers']==closure['helpers'],'production measurements require exact declared derived helper closure')
        planned=self.run['planned'];require(planned and len(planned)==len({tuple(x) for x in planned}) and all(type(s) is int and s>=0 for _,s in planned),'complete unique production candidate identities required')
        ref=self.run['helpers']['audit_lift_oracle.py'];spec=importlib.util.spec_from_file_location('_private_production_lift_contract',ref['path']);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        self.helper=module;self._builds={};self._supplements={};self._runtime_locks={}

    def _build(self,label):
        result=super()._build(label);entry,build,original,config=result
        require(self._runtime_locks[label]['mode']=='production','calibration runtime cannot supply production measurements')
        production_subject(config,calibration_only=False)
        require(config['verification_profile']==self.profile['id'],'production task/policy mismatch')
        descriptors=[]
        for ref in build['native_files']:
            if Path(ref['path']).suffix=='.json':
                value=read_ref(ref,self.root)
                if value.get('schema_version')=='native_task_v2':descriptors.append(require_production_descriptor(value))
        require(len(descriptors)==1 and descriptors[0]['config']==config,'unique current production descriptor required')
        return result

    def load_sample(self,*args,**kwargs):
        sample=super().load_sample(*args,**kwargs)
        validate_production_model(self.profile,sample['model_fields_sha256'])
        return sample

    def seed_receipt(self,label,seed,dynamic_ref,path_ref,native_ref,entry_ref,entry_run_ref):
        """Every non-unknown fact derives from current-task raw measured values."""
        from . import lift_entry
        from .lift_global_controls import _original_tool
        sample=self.load_sample(label,seed,dynamic_ref,path_ref,supplemental_native_binding_ref=native_ref,path_helper_ref=self.run['helpers']['audit_lift_paths.py'])
        evaluation=read_ref(self.policy['evaluation'],self.root);validate_evaluation(evaluation,sample['cap_profile']);register(sample['registry'],self.policy['evaluation'])
        checks,observations=evaluate_seed(sample,evaluation,self.policy['evaluation'],self.profile['id'])
        # Preserve all original entry validation bodies. Route ONLY the pinned
        # registration tool import through its exact3-source private namespace.
        original_loader=lift_entry._module
        def metadata_module(ref,name):
            return _original_tool(ref) if ref==self.policy['registration_tool'] else original_loader(ref,name)
        globals_=dict(lift_entry.load_player_entry.__globals__,_module=metadata_module)
        load=FunctionType(lift_entry.load_player_entry.__code__,globals_,lift_entry.load_player_entry.__name__)
        entry=load(self,sample,entry_ref,entry_run_ref,self.policy['evaluation'])
        checks,entry_observations=lift_entry.merge_entry_checks(checks,entry,sample,evaluation,self.profile['id']);observations['actual_adapter_entry']=entry_observations
        for ref in (self.run_ref,self.run['policy'],self.policy['profile'],self.policy['calibration'],self.policy['helpers'],file_ref(Path(lift_entry.__file__))):register(sample['registry'],ref)
        # Entry merging updates evidence_ids; include policy/source provenance
        # on every final required check without asserting additional facts.
        for check in checks:check['evidence_refs']=list(sample['registry'])
        report=combine_checks(sample['build']['task_id'],sample['build']['config']['sha256'],seed,self.profile['id'],SEED_CHECKS,checks)
        return dict(report=report,evidence_registry=sample['registry'],observations=observations,qualified=False,profile_enabled=False,metadata_adaptations=['original registration import only: own exact3-source namespace; native entry validation and measurements unchanged'])

    def global_receipt(self,label,seed,dynamic_ref,path_ref,native_ref,goal_ref,reopen_ref):
        from . import lift_global_controls as controls
        sample=self.load_sample(label,seed,dynamic_ref,path_ref,supplemental_native_binding_ref=native_ref,path_helper_ref=self.run['helpers']['audit_lift_paths.py'])
        registry=sample['registry'];evidence=sample['evidence_ids'];pid=self.profile['id']
        checks=[_check('config_bindings','pass',pid,evidence,'current production config/source bindings and actual compile execution revalidated'),_check('native_model_fidelity','pass',pid,evidence,'current production exported/live model exact41 comparison revalidated',[_measurement('compared_native_fields',41,'count')])]
        # A new explicitly locked helper hash is the trust root, never a receipt
        # self-asserted producer. All original row/model/state checks are reused.
        helper=self.run['helpers']['audit_lift_goal_controls.py'];goals=read_ref(goal_ref,self.root)
        require(goals['helper']==helper,'production goal receipt producer is not the locked derived helper')
        globals_=dict(controls.validate_goal_controls.__globals__,GOAL_HELPER_SHAS={helper['sha256']})
        validate=FunctionType(controls.validate_goal_controls.__code__,globals_,controls.validate_goal_controls.__name__)
        for result in (validate(goal_ref,sample['entry']['build'],self.root),controls.validate_reopen_controls(reopen_ref,sample['entry']['build'],self.root)):
            checks.append(result['check'])
            for key,ref in result['evidence_registry'].items():require(register(registry,ref)==key,'production global registry identity changed')
        for ref in (self.run_ref,self.run['policy'],self.policy['profile'],self.policy['calibration'],self.policy['helpers'],file_ref(Path(controls.__file__))):register(registry,ref)
        # Fidelity must specifically name the actual MJCF and comparison.
        build=sample['build'];bundle=Path(sample['entry']['bundle']);status=read_ref(file_ref(bundle/'native-build-status.json'),self.root)
        for ref in (status['model_fidelity_evidence'],*build['native_files']):register(registry,ref)
        for check in checks:check['evidence_refs']=list(registry)
        return dict(report=combine_checks(build['task_id'],build['config']['sha256'],None,pid,GLOBAL_CHECKS,checks),evidence_registry=registry,qualified=False,profile_enabled=False,metadata_adaptations=['goal validation body unchanged; only exact production helper Ref allowlist differs from old calibration namespace'])
