"""Soft base-layout comparisons. No admission thresholds or seed perturbations."""
from collections import defaultdict
import math
from .identity import canonical, task_identity


def _rotation(rpy):
    r,p,y=rpy;cr,sr=math.cos(r),math.sin(r);cp,sp=math.cos(p),math.sin(p);cy,sy=math.cos(y),math.sin(y)
    return [[cy*cp,cy*sp*sr-sy*cr,cy*sp*cr+sy*sr],
            [sy*cp,sy*sp*sr+cy*cr,sy*sp*cr-cy*sr],[-sp,cp*sr,cp*cr]]


def _features(config):
    definition=config['definition'];parameters={p['entity']:p for p in config['initialization_parameters']}
    roles={e['id']:[e['asset_ref'],e['role'],sorted(e['affordance_refs'])] for e in definition['entities']}
    for entity in roles:
        source_roles=sorted((r['structure_id'],b['role']) for r in definition['references'] for b in r['role_bindings'] if entity in b['entities'])
        goal_roles=[]
        for c in definition['goal']['conditions']:
            if c['subject'].split('.')[0]==entity:goal_roles.append(['subject',c['predicate'],c['profile_ref']])
            if c['target'] and c['target'].split('.')[0]==entity:goal_roles.append(['target',c['predicate'],c['target'].partition('.')[2],c['profile_ref']])
        roles[entity]=canonical([roles[entity],source_roles,sorted(goal_roles)])
    features=defaultdict(list)
    for entity,role in roles.items():
        p=parameters[entity];rotation=_rotation(p['rpy_rad'])
        features[canonical(['world',role])].append(p['position_m']+[x for row in rotation for x in row])
        for other,other_role in roles.items():
            if entity==other:continue
            q=parameters[other];other_rotation=_rotation(q['rpy_rad'])
            # Translation and orientation in the first object's actual frame.
            delta=[a-b for a,b in zip(q['position_m'],p['position_m'])]
            relative=[sum(rotation[k][i]*delta[k] for k in range(3)) for i in range(3)]
            relative_rotation=[sum(rotation[k][i]*other_rotation[k][j] for k in range(3)) for i in range(3) for j in range(3)]
            features[canonical(['relative',role,other_role])].append(relative+relative_rotation)
    mount=config.get('workspace_parameters',{}).get('mount_transform',dict(position_m=[0.,0.,0.],rpy_rad=[0.,0.,0.]))
    features['robot_mount']=[mount['position_m']+[x for row in _rotation(mount['rpy_rad']) for x in row]]
    return {key:sorted(rows) for key,rows in features.items()}


def layout_distance(a,b):
    """Continuous soft distance, or None for incomparable object/goal roles.

    World positions preserve robot-relative placement; directed relative poses
    preserve arrangement. Rotation matrices handle angle wrap. Identical role
    groups are multisets independent of names/list order. Meters and rotation
    matrix entries form a ranking heuristic, never a physical metric or gate.
    Seed dispersions, instruction prose and task IDs deliberately do not enter.
    """
    left,right=_features(a),_features(b)
    if left.keys()!=right.keys() or any(len(left[k])!=len(right[k]) for k in left):return None
    errors=[(x-y)**2 for key in left for u,v in zip(left[key],right[key]) for x,y in zip(u,v)]
    return math.sqrt(sum(errors)/len(errors)) if errors else 0.


def learning_key(config):
    definition=config['definition']
    return (definition['gap_id'],definition['learning_intent']['question_code'],
            task_identity(definition)['proposal_fingerprint'])


def layout_priorities(records, tasks):
    """Rank active redundant layouts relative to earlier validated journal rows.

    Distinct registered gaps, question codes or semantic condition structures
    remain unpenalized. Reworded explanations do not create a new learning key.
    Every finite distance remains eligible; there is no similarity cutoff.
    """
    scores={};keys={task_id:learning_key(config) for task_id,config in records.items()}
    for task_id,config in records.items():
        current=tasks[task_id]
        if current['state'] in ('skipped','delivered'):continue
        prior=[old for other,old in records.items() if other!=task_id
               and (tasks[other]['proposal_seq'],other)<(current['proposal_seq'],task_id)
               and keys[other]==keys[task_id]]
        distances=[distance for old in prior if (distance:=layout_distance(config,old)) is not None]
        scores[task_id]=1/(1+min(distances)) if distances else 0.
    ranks={score:index for index,score in enumerate(sorted(set(scores.values())))}
    return {task_id:ranks[score] for task_id,score in scores.items()}
