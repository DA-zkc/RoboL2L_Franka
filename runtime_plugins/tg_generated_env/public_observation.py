"""Common RGB visibility check for any public task-region marker.

Use the ordinary configured camera image. A same-state visual-only ablation
establishes that the marker contributes visible pixels; it is restored even if
rendering fails. This is not a policy-success or private-oracle visualization.
"""
from task_proposer.contracts import require


def compare_marker_images(observed,rendered,hidden):
    """Pure pixel assertion, compatible with normal camera vertical conventions."""
    require(observed and len(observed)==len(rendered)==len(hidden),'camera image height mismatch')
    width=len(observed[0]);require(width>0 and all(len(row)==width for image in (observed,rendered,hidden) for row in image),'camera image width mismatch')
    normal=observed==rendered or observed==list(reversed(rendered))
    changed=0
    for arow,brow in zip(rendered,hidden):
        for a,b in zip(arow,brow):
            require(len(a)==len(b)==3,'ordinary RGB images required')
            require(all(type(v) in (int,float) and 0<=v<=255 for v in [*a,*b]),'invalid camera RGB sample')
            changed+=int(any(abs(x-y)>1 for x,y in zip(a,b)))
    return dict(normal_observation_matches_render=normal,changed_pixels=changed,total_pixels=width*len(observed),visible=normal and changed>0)


def check_public_goal_visibility(context):
    """Run inside the existing reset native context; starts no scene or process."""
    import numpy as np
    import hashlib
    from .goal_regions import COLORS
    env=context.entry;model=context.model;data=context.data
    regions=env._tg.get('public_goal_regions',[])
    if not regions:return dict(status='pass',applicable=False,regions=[],scope='no_public_region_markers')
    raw=context.adapter._raw_observation
    cameras={name[:-6]:np.asarray(value) for name,value in raw.items() if name.endswith('_image') and np.asarray(value).ndim==3 and np.asarray(value).shape[-1]==3}
    require(cameras,'ordinary Player RGB observation missing')
    initial=dict(time=float(data.time),qpos=data.qpos.copy(),qvel=data.qvel.copy());rgba=model.geom_rgba.copy();results=[]
    try:
        for region in regions:
            names=['tg_public_goal_'+region['condition_id']+'_'+str(i) for i in range(4)]
            ids=[int(model.geom(name).id) for name in names]
            require(all(model.geom_contype[g]==0 and model.geom_conaffinity[g]==0 and model.geom_group[g]==1 for g in ids),'public marker changes physical collision or is not a normal visual geom')
            require(all(np.allclose(model.geom_rgba[g],COLORS[region['color']],rtol=0,atol=1e-7) for g in ids),'public label/marker color mismatch')
            require(region['label'].lower() in context.config['definition']['instruction'].lower(),'normal task instruction omits region label')
            views=[]
            for camera,observed in cameras.items():
                height,width=observed.shape[:2]
                normal=np.asarray(env.sim.render(height=height,width=width,camera_name=camera,depth=False)).copy()
                try:
                    model.geom_rgba[ids,3]=0
                    hidden=np.asarray(env.sim.render(height=height,width=width,camera_name=camera,depth=False)).copy()
                finally:model.geom_rgba[:]=rgba
                check=compare_marker_images(observed.tolist(),normal.tolist(),hidden.tolist())
                views.append(dict(camera=camera,ordinary_rgb_sha256=hashlib.sha256(observed.tobytes()).hexdigest(),**check))
            results.append(dict(condition_id=region['condition_id'],label=region['label'],native_geoms=names,cameras=views,visible=any(v['visible'] for v in views)))
    finally:model.geom_rgba[:]=rgba
    require(float(data.time)==initial['time'] and np.array_equal(data.qpos,initial['qpos']) and np.array_equal(data.qvel,initial['qvel']),'public visibility check changed physical state')
    return dict(status='pass' if all(r['visible'] for r in results) else 'fail',applicable=True,regions=results,scope='ordinary_Player_RGB_marker_visibility_not_task_success',physical_state_unchanged=True,visual_state_restored=bool(np.array_equal(model.geom_rgba,rgba)))
