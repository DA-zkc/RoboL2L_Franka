"""Differential semantics against the actual immutable 5a23 native collector."""
import hashlib
import os
from pathlib import Path
import types
import unittest


@unittest.skipUnless(os.environ.get('RUN_MUJOCO_TESTS')=='1','requires locked native runtime')
class NativeInertiaBatchTests(unittest.TestCase):
    def test_live_weld_inertia_matches_frozen_full_measurement(self):
        import mujoco
        import numpy as np
        from task_generator import physics
        self.assertTrue(callable(getattr(physics,'mass_inertia_valid',None)), 'batch helper required')
        path=Path(__file__).parents[1]/'fixtures'/'physics-5a23-reference.txt'
        source=path.read_bytes()
        self.assertEqual(hashlib.sha256(source).hexdigest(),'1f4b07380be406412afddaceef6e4dadc05d458ddcf60239e5f135b1d9c6c2d6')
        frozen=types.ModuleType('frozen_physics_5a23');exec(compile(source,str(path),'exec'),frozen.__dict__)
        bodies=[]
        for group in range(12):
            children=''.join(f'<body pos="{.03*(i%2)} {.03*(i//2)} .01" euler=".3 .2 .1"><geom type="box" size=".01 .02 .03" mass=".1"/></body>' for i in range(4))
            bodies.append(f'<body name="g{group}" pos="{group*.2} 0 .4"><freejoint/>{children}</body>')
        model=mujoco.MjModel.from_xml_string('<mujoco><worldbody>'+''.join(bodies)+'<body name="fixed_empty"/></worldbody></mujoco>')
        data=mujoco.MjData(model);mujoco.mj_forward(model,data)
        roots=[int(model.body('g'+str(i)).id) for i in range(12)]
        original={name:getattr(model,name).copy() for name in ('body_mass','body_inertia')}
        poses={name:getattr(data,name).copy() for name in ('xipos','ximat','qpos')}
        group=np.flatnonzero(model.body_weldid==model.body_weldid[roots[0]])
        def compare(label):
            with self.subTest(case=label),np.errstate(all='ignore'):
                self.assertEqual(physics.measure_native(model,data,roots),frozen.measure_native(model,data,roots))
        def reset():
            for name,value in original.items():getattr(model,name)[:]=value
            for name,value in poses.items():getattr(data,name)[:]=value
        compare('massless moving roots with massive welded children')
        for name,value in [('body_mass',-1.),('body_mass',float('nan')),('body_mass',float('inf')),('body_inertia',-1.),('body_inertia',float('nan')),('body_inertia',float('inf'))]:
            reset();getattr(model,name)[group[-1]]=value;compare((name,value))
        reset();model.body_mass[group]=0;model.body_inertia[group]=0;compare('zero moving group')
        reset();model.body_inertia[group]=0;compare('noncollinear point masses')
        reset();model.body_inertia[group]=0;data.xipos[group]=data.xipos[group[0]];compare('zero aggregate inertia')
        for epsilon in (0.,1e-16,1e-12,1e-8):
            reset();model.body_inertia[group]=0
            line=np.arange(len(group))[:,None]*np.array([[.013,.021,.034]])
            line[-1,1]+=epsilon;data.xipos[group]=line+1e6
            compare(('near singular collinear point masses',epsilon))
        reset();model.body_inertia[group[-1]]=[1.,0.,0.];compare('triangle violation')
        for name in ('xipos','ximat'):
            reset();getattr(data,name)[group[-1]]=float('nan');compare('moving '+name+' NaN')
            reset();getattr(data,name)[0]=float('nan');compare('unselected static '+name+' NaN')
        for shift in (1e6,1e12,1e16):
            reset();data.xipos[:]+=shift;compare(('large world inertial offset',shift))
        rng=np.random.default_rng(173)
        for trial in range(80):
            reset()
            for root in roots:
                joint=int(model.body_jntadr[root]);adr=int(model.jnt_qposadr[joint]);data.qpos[adr:adr+3]+=rng.normal(0,.01,3)
                quat=rng.normal(size=4);data.qpos[adr+3:adr+7]=quat/np.linalg.norm(quat)
            mujoco.mj_forward(model,data)
            # Mutable parameters are deliberately not followed by forward.
            model.body_mass[:]*=10.**rng.uniform(-8,8,model.nbody)
            model.body_inertia[:]*=10.**rng.uniform(-8,8,(model.nbody,1))
            compare(('live randomized model/state',trial))
        reset();model.body_mass[group[-1]]=1e308;data.xipos[group[-1]]=[1e200]*3;compare('overflow rejection')
        fixed=mujoco.MjModel.from_xml_string('<mujoco><worldbody><body><geom size=".01"/></body></worldbody></mujoco>');fd=mujoco.MjData(fixed);mujoco.mj_forward(fixed,fd)
        self.assertEqual(physics.measure_native(fixed,fd,[1]),frozen.measure_native(fixed,fd,[1]))


        # No body-count limit: large welded groups exercise reduction error and
        # the original arithmetic fallback at nearly singular / overflow edges.
        children=''.join('<body><geom size=".01" mass=".1"/></body>' for _ in range(160))
        model=mujoco.MjModel.from_xml_string('<mujoco><worldbody><body><freejoint/>'+children+'</body></worldbody></mujoco>')
        data=mujoco.MjData(model);mujoco.mj_forward(model,data);roots=[1]
        members=np.flatnonzero(model.body_weldid==1)
        for epsilon in (0.,1e-15,1e-9):
            model.body_inertia[members]=0
            data.xipos[members]=np.arange(len(members))[:,None]*np.array([[.013,.021,.034]])
            data.xipos[members[-1],1]+=epsilon
            compare(('161-member near singular group',epsilon))
        data.xipos[members]=[1e16,1e16,1e16];model.body_inertia[members]=1.
        for factor in (1.-1e-15,1.,1.+1e-15):
            model.body_mass[members]=np.finfo(float).max/len(members)*factor
            compare(('extreme finite mass at same position',factor))
        # Frozen np.sum can overflow while a sequential batch reduction remains
        # finite, even with every individual mass finite and nonnegative.
        extreme_rng=np.random.default_rng(31)
        for _ in range(10):raw=10.**extreme_rng.uniform(-3,3,len(members))
        model.body_mass[members]=(raw/raw.sum())*np.finfo(float).max
        compare('frozen total overflows but batch total is finite')
