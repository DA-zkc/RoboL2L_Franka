"""Source-stage predecessor states, independent of operation families."""
from task_proposer.contracts import require


def stage_plan(config):
    task=config['definition'];goal=task['goal'];conditions=[c['id'] for c in goal['conditions']]
    if goal['mode']=='simultaneous_terminal':return [dict(stage_id='simultaneous',condition_ids=conditions,predecessors=[])]
    composition=task.get('composition')
    rows=[dict(stage_id=s['stage_id'],condition_ids=list(s['condition_ids'])) for s in composition['stages']] if composition else [dict(stage_id=cid,condition_ids=[cid]) for cid in conditions]
    owner={cid:row['stage_id'] for row in rows for cid in row['condition_ids']}
    require(set(owner)==set(conditions),'stage condition coverage differs')
    edges={(e['before'],e['after']) for e in composition.get('dependencies',[])} if composition else set()
    edges.update((owner[a],owner[b]) for a,b in goal.get('order_edges',[]) if owner[a]!=owner[b])
    remaining={row['stage_id']:row for row in rows};require(len(remaining)==len(rows),'duplicate stage')
    require(all(a in remaining and b in remaining and a!=b for a,b in edges),'invalid stage dependencies')
    result=[];done=set()
    while remaining:
        ready=[sid for sid in remaining if all(a in done for a,b in edges if b==sid)]
        require(ready,'cyclic source stage dependencies')
        for sid in ready:
            row=remaining.pop(sid);result.append(dict(row,predecessors=sorted(a for a,b in edges if b==sid)));done.add(sid)
    return result


def predecessor_values(stage_id,plan,changes):
    rows={row['stage_id']:row for row in plan};require(stage_id in rows,'unknown stage')
    def ancestors(sid):
        found=set()
        for parent in rows[sid]['predecessors']:found.add(parent);found.update(ancestors(parent))
        return found
    required=ancestors(stage_id);values={};writers={};conflicts=[]
    require(required<=set(changes),'predecessor candidate state missing')
    for row in plan:
        sid=row['stage_id']
        if sid not in required:continue
        for name,value in changes[sid].items():
            if name in values and values[name]!=value and writers[name] not in ancestors(sid):conflicts.append(dict(joint=name,stages=[writers[name],sid]))
            values[name]=list(value);writers[name]=sid
    return dict(status='unknown' if conflicts else 'pass',joint_values=values,predecessor_stages=sorted(required),conflicts=conflicts)


def changed_joint_values(context,before,after):
    """Only actual qpos changes participate in branch merging, not full snapshots."""
    result={}
    for joint in range(context.model.njnt):
        address=int(context.model.jnt_qposadr[joint]);size=(7,4,1,1)[int(context.model.jnt_type[joint])]
        initial=before.qpos[address:address+size].tolist();final=after.qpos[address:address+size].tolist()
        if initial!=final:
            name=context.entry.sim.model.joint_id2name(joint);require(name,'stage joint needs stable source name');result[name]=final
    return result
