"""One private native scene to inspect actual failed gripper mapping; no pass."""
import argparse,hashlib,importlib,importlib.util,json,sys
from pathlib import Path


def main():
 p=argparse.ArgumentParser();p.add_argument('--bundle',type=Path,required=True);p.add_argument('--contract',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--seed',type=int,required=True);a=p.parse_args()
 from task_proposer.artifacts import file_ref,publish
 from task_proposer.identity import canonical
 from runtime_plugins.tg_generated_env import native_benchmark
 from runtime_plugins.tg_generated_env.native_domain import register_native_problem
 register_native_problem();prefix=native_benchmark().__name__.rsplit('.',1)[0]
 spec=importlib.util.spec_from_file_location('exact_gripper_contract_diagnostic',a.contract);contract=importlib.util.module_from_spec(spec);spec.loader.exec_module(contract)
 w=importlib.import_module(prefix+'.envs').OffScreenRenderEnv(bddl_file_name=str(a.bundle/'task.bddl'),camera_heights=64,camera_widths=64)
 try:
  w.seed(a.seed);w.reset();e=w.env;r=e.robots[0];m=e.sim.model._model;d=e.sim.data._data
  plan=contract.panda_initial_hold_plan(m,d,r);result=contract.apply_initial_hold(plan,d,r)
  rows=[dict(name=n,id=int(m.joint(n).id),qpos=float(d.qpos[int(m.jnt_qposadr[int(m.joint(n).id)])]),range=m.jnt_range[int(m.joint(n).id)].tolist()) for n in r.gripper.joints]
  report=dict(schema_version='private_place_gripper_diagnostic_v1',plan=plan,result=result,actual_gripper_type=type(r.gripper).__name__,actual_controller_type=type(r.controller).__name__,actual_gripper_current_action=r.gripper.current_action.tolist(),joint_rows=rows,contract=file_ref(a.contract),helper=file_ref(__file__),qualified=False)
 finally:w.close()
 publish(a.output,canonical(report).encode());print(canonical(report))


if __name__=='__main__':main()
