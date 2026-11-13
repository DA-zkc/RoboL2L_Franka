"""Distinct task-entity states at the original registration reopen resolution.

This is a sampling/retention rule, not a new geometry range or physics checker.
Snapshots must come from the origin-validated native verifier/capture producer;
these helpers do not turn a caller-authored snapshot into native evidence.
"""
import ast
import inspect
import math

from task_proposer.artifacts import file_ref,read_ref
from task_proposer.contracts import require
from .native_registration import ORIGINAL_SOURCES

_FIELDS={'position_tolerance':'position_tolerance_m',
         'rotation_tolerance':'rotation_tolerance_deg','joint_tolerance':'joint_tolerance'}


def registration_state_resolution(verify_reopen=None):
    """Use defaults from the exact unchanged registration tool, never new caps."""
    if verify_reopen is None:
        from tools.register_libero_family import verify_reopen
    source=file_ref(inspect.getfile(verify_reopen))
    policy=dict(schema_version='native_initial_state_resolution_v1',source=source)
    defaults=inspect.signature(verify_reopen).parameters
    policy.update({field:defaults[name].default for name,field in _FIELDS.items()})
    return _resolution(policy)


def _resolution(policy):
    require(policy.get('schema_version')=='native_initial_state_resolution_v1','unknown initial state resolution')
    source=policy['source'];raw=read_ref(source,json_value=False)
    require(source['sha256']==ORIGINAL_SOURCES['tools/register_libero_family.py'],'initial state resolution requires locked original registration source')
    function=next(node for node in ast.parse(raw).body if isinstance(node,ast.FunctionDef) and node.name=='verify_reopen')
    defaults=dict(zip([arg.arg for arg in function.args.args][-len(function.args.defaults):],
                      [ast.literal_eval(value) for value in function.args.defaults]))
    for name,field in _FIELDS.items():
        value=policy[field]
        require(type(value) in (int,float) and math.isfinite(value) and value>0 and value==defaults[name],
                'initial state resolution differs from locked original reopen defaults')
    return policy


def sampling_variation(config):
    """A constant declared entity distribution has support at most one state.

    All task entities, including backgrounds, count. Robot/reset RNG noise does
    not create a declared object distribution. A nonconstant declaration does
    not itself prove enough distinct measured states or any passing seeds.
    """
    entities={entity['id'] for entity in config['definition']['entities']}
    parameters=config['initialization_parameters']
    require(len(parameters)==len(entities) and {row['entity'] for row in parameters}==entities,
            'complete task entity sampling parameters required')
    varying=[]
    for row in parameters:
        for field in ('position_radius_m','rotation_radius_rad'):
            value=row[field]
            require(type(value) in (int,float) and math.isfinite(value) and value>=0,'invalid declared seed sampling radius')
            if value>0:varying.append(dict(entity=row['entity'],field=field))
        for joint in row['joints']:
            low,high=joint['range_rad_or_m']
            require(all(type(value) in (int,float) and math.isfinite(value) for value in (low,high)) and low<=high,
                    'invalid declared seed joint interval')
            require(joint['distribution'] in ('constant','uniform') and (joint['distribution']!='constant' or low==high),
                    'invalid declared seed joint distribution')
            if low<high:varying.append(dict(entity=row['entity'],field='joints/'+joint['joint_ref']))
    return dict(status='variable' if varying else 'needs_generator_revision',
                reason='declared_task_entity_sampling_varies' if varying else 'all_task_entity_initialization_distributions_constant',
                varying_fields=varying)


def task_entity_state(config,snapshot):
    """Extract only actual task entity poses/internal joints, ignoring robot/time."""
    names=sorted(entity['id'] for entity in config['definition']['entities'])
    require(snapshot.get('init_mode')=='seeded' and snapshot.get('frame')=='world'
            and snapshot.get('init_state_index') is None,'actual seeded world initial state required')
    require(set(names)<=set(snapshot['objects']) and set(names)<=set(snapshot['poses']),
            'initial state lacks configured task entity')
    def vector(value,count=None):
        require(isinstance(value,list) and value and (count is None or len(value)==count)
                and all(type(x) in (int,float) and math.isfinite(x) for x in value),'finite task entity state vector required')
        return list(value)
    poses={name:dict(position_m=vector(snapshot['poses'][name]['position_m'],3),
                     rpy_deg=vector(snapshot['poses'][name]['rpy_deg'],3)) for name in names}
    joints={}
    for name,joint in snapshot['joints'].items():
        if joint['object'] not in names or joint['type']==0:continue
        require(type(joint['type']) is int and joint['type'] in (1,2,3),'unknown task entity joint type')
        joints[name]=dict(object=joint['object'],type=joint['type'],qpos=vector(joint['qpos']))
    return dict(scene=dict(task=snapshot['task'],objects={name:snapshot['objects'][name] for name in names}),poses=poses,joints=joints)


def _same(first,second,resolution):
    require(first['scene']==second['scene'] and first['joints'].keys()==second['joints'].keys(),
            'initial state task entity scene/joint identity changed')
    for name,pose in first['poses'].items():
        other=second['poses'][name]
        if math.dist(pose['position_m'],other['position_m'])>resolution['position_tolerance_m']:return False
        angle=math.sqrt(sum(((a-b+180)%360-180)**2 for a,b in zip(pose['rpy_deg'],other['rpy_deg'])))
        if angle>resolution['rotation_tolerance_deg']:return False
    for name,joint in first['joints'].items():
        other=second['joints'][name]
        require(joint['object']==other['object'] and joint['type']==other['type'] and len(joint['qpos'])==len(other['qpos']),
                'initial state task joint binding changed')
        if any(abs(a-b)>resolution['joint_tolerance'] for a,b in zip(joint['qpos'],other['qpos'])):return False
    return True


def equivalent_task_states(config,first,second,*,resolution=None):
    policy=registration_state_resolution() if resolution is None else _resolution(resolution)
    return _same(task_entity_state(config,first),task_entity_state(config,second),policy)


def eligible_seed_ids(config,candidates,*,root=None,resolution=None,config_hash=None):
    """Deterministic pairwise-distinct representatives from passing native states.

    The smallest seed represents an equivalent state; duplicate multiplicity
    cannot weight uniform retention. There are no rounding bins. Nonconstant
    distributions with fewer than fifteen states are not declared impossible.
    """
    policy=registration_state_resolution() if resolution is None else _resolution(resolution)
    rows=sorted(candidates,key=lambda row:row['seed']);seeds=[row['seed'] for row in rows]
    require(all(type(seed) is int and seed>=0 for seed in seeds) and len(seeds)==len(set(seeds)),'unique nonnegative candidate seed IDs required')
    passed=[]
    for row in rows:
        report=read_ref(row['report'],root)
        require(report['task_id']==config['definition']['task_id'] and report['seed']==row['seed']
                and report['status']==row['status'],'initial state candidate report identity changed')
        if config_hash is not None:require(report['config_hash']==config_hash,'initial state report configuration hash changed')
        if row['status']=='pass':passed.append(row)
    result=dict(status='ready',reason='measured_distinct_task_entity_states',passed_seed_ids=[row['seed'] for row in passed],
                eligible_seed_ids=[],duplicate_seed_ids=[],duplicate_states=[],missing_initial_state_seed_ids=[],
                unique_state_count=0,duplicate_count=0)
    variation=sampling_variation(config)
    if variation['status']=='needs_generator_revision':
        return dict(result,status=variation['status'],reason=variation['reason'])
    representatives=[]
    for row in passed:
        if row.get('initial_state') is None:
            result['missing_initial_state_seed_ids'].append(row['seed']);continue
        snapshot=read_ref(row['initial_state'],root)
        require(snapshot['seed']==row['seed'],'initial state seed differs from passing report')
        state=task_entity_state(config,snapshot)
        duplicate=next((seed for seed,old in representatives if _same(old,state,policy)),None)
        if duplicate is None:
            representatives.append((row['seed'],state));result['eligible_seed_ids'].append(row['seed'])
        else:
            result['duplicate_seed_ids'].append(row['seed'])
            result['duplicate_states'].append(dict(seed=row['seed'],representative_seed=duplicate))
    result.update(unique_state_count=len(representatives),duplicate_count=len(result['duplicate_seed_ids']))
    if result['missing_initial_state_seed_ids']:result.update(status='awaiting_evidence',reason='passing_initial_state_evidence_missing')
    return result
