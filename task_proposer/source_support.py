"""Shared source workspace connectivity contract, not a physical feasibility proof."""
from .contracts import require


def support_paths(task, assets, anchor):
    require(anchor in ('workspace.table','workspace.world'),'explicit supported workspace anchor required')
    entities={e['id']:e for e in task['entities']};parent={}
    for relation in task['scene']['relations']:
        if relation['kind'] not in ('on','inside','fixed_to'):continue
        subject=relation['subject'];target=relation['target']
        require(subject in entities,'support relation subject is not an entity: '+subject)
        if target.startswith('workspace.'):
            require(target==anchor,'scene relation differs from source workspace anchor')
            if anchor=='workspace.world':
                require(relation['kind']=='fixed_to' and assets[entities[subject]['asset_ref']].get('native_kind')=='fixture','world workspace needs an actual fixed fixture; it is not a support surface')
        else:target=target.split('.')[0]
        require(subject not in parent or parent[subject]==target,'multiple support parents for '+subject)
        parent[subject]=target
    for entity,definition in entities.items():
        asset=assets[definition['asset_ref']]
        if anchor=='workspace.table' and entity not in parent and asset.get('native_kind')=='fixture' and asset.get('preassembled_evidence'):
            parent[entity]=anchor
    for entity in entities:
        current=entity;seen=set()
        while current!=anchor:
            require(current not in seen and current in parent,
                    'source support-scene domain needs an explicit path to its workspace: '+entity+' -> '+anchor+' (stopped at '+current+')')
            seen.add(current);current=parent[current]
    return parent


def proposal_support_issue(task, space):
    profiles={p['id']:p for p in space['profiles']}
    contract=profiles.get(task['scene']['workspace_profile'],{}).get('parameters',{}).get('source_support')
    if not contract:return None  # Legacy catalogs without source domain recipes.
    assets={a['asset_ref']:profiles.get(a['physical_definition_ref'],{}).get('parameters',{}).get('source_support',{}) for a in space['assets']}
    try:support_paths(task,assets,contract['workspace_anchor'])
    except (ValueError,KeyError) as error:
        return dict(code='source_support_path_missing',path='/scene/relations',detail=str(error),workspace_anchor=contract['workspace_anchor'])
    return None
