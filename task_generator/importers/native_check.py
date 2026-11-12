"""Compile source and adapted assets in the pinned native MuJoCo interpreter."""
import argparse
import json
import math

FIELDS=('nbody','ngeom','njnt','nq','nv','nmesh','nu',
        'body_mass','body_inertia','body_pos','body_quat','body_ipos','body_iquat',
        'geom_type','geom_size','geom_pos','geom_quat','geom_friction','geom_rgba',
        'geom_contype','geom_conaffinity','geom_margin','geom_gap','geom_solref','geom_solimp',
        'jnt_type','jnt_axis','jnt_pos','jnt_range','jnt_limited',
        'mesh_vert','mesh_face','actuator_gear','actuator_gainprm','actuator_biasprm',
        'geom_condim','geom_solmix','geom_priority','dof_damping','dof_armature','body_gravcomp')


def _values(value):
    if hasattr(value,'flat'):
        return tuple(value.shape),list(value.flat)
    if isinstance(value,(list,tuple)):
        shape,flat=(),[]
        for item in value:
            child_shape,child_flat=_values(item)
            if flat and child_shape != shape:
                raise ValueError('irregular numeric model data')
            shape=child_shape;flat.extend(child_flat)
        return (len(value),)+shape,flat
    return (),[value]


def compare_models(source, adapted, *, fields=FIELDS):
    checks=[]
    for field in fields:
        if not hasattr(source,field) or not hasattr(adapted,field):
            checks.append({'field':field,'pass':False,'reason':'required_native_field_missing'})
            continue
        shape,a=_values(getattr(source,field));other_shape,b=_values(getattr(adapted,field))
        okay=shape == other_shape and len(a) == len(b)
        if okay:
            okay=all(math.isfinite(float(x)) and math.isfinite(float(y))
                     and math.isclose(float(x),float(y),rel_tol=1e-12,abs_tol=1e-12) for x,y in zip(a,b))
        checks.append({'field':field,'pass':okay,'reason':'equal_native_physics' if okay else 'native_physics_changed'})
    return {'status':'pass' if all(c['pass'] for c in checks) else 'fail','checks':checks,
            'scope':'compiled_asset_fidelity_only_not_task_validity'}


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--source',required=True);p.add_argument('--adapted',required=True)
    a=p.parse_args()
    import mujoco
    result=compare_models(mujoco.MjModel.from_xml_path(a.source),mujoco.MjModel.from_xml_path(a.adapted))
    result['mujoco_version']=mujoco.__version__
    print(json.dumps(result))
    return 0 if result['status']=='pass' else 1


if __name__ == '__main__':raise SystemExit(main())
