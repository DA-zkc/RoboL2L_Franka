"""G1 fixture preparation: capture actual simulator state, never a dummy vector."""
import argparse
import hashlib
import json
from pathlib import Path


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--bundle',type=Path,required=True)
    p.add_argument('--seed',type=int,default=1001)
    a=p.parse_args()
    import numpy as np
    from runtime_plugins.tg_generated_env import native_benchmark
    module=native_benchmark().__name__.rsplit('.',1)[0]
    import importlib
    OffScreenRenderEnv=importlib.import_module(module+'.envs').OffScreenRenderEnv
    env=OffScreenRenderEnv(bddl_file_name=str(a.bundle/'task.bddl'),camera_heights=128,camera_widths=128)
    try:
        env.seed(a.seed)
        obs=env.reset()
        state=np.asarray(env.get_sim_state()).reshape(-1)
        assert state.size > 0 and np.isfinite(state).all()
        images=[v for k,v in obs.items() if k.endswith('_image')]
        assert images and all(np.isfinite(v).all() for v in images)
        assert not env.check_success(), 'fixture is already solved'
        state_data=(json.dumps([state.tolist()],allow_nan=False)+'\n').encode()
        output=a.bundle/'native-states.json'
        output.write_bytes(state_data)
        data={'schema_version':'generated_suite_registry_v1','suites':[
            {'name':'tg_g1_f02','task_name':'tg_g1_f02_task','bddl_path':'task.bddl',
             'bddl_sha256':hashlib.sha256((a.bundle/'task.bddl').read_bytes()).hexdigest(),
             'init_states_path':output.name,'init_states_sha256':hashlib.sha256(state_data).hexdigest()}]}
        (a.bundle/'registry-native.json').write_text(json.dumps(data,indent=2))
        print(json.dumps({'native_state_values':int(state.size),'images':len(images),'seed':a.seed,'source':'actual_native_reset'}))
    finally:
        env.close()


if __name__ == '__main__':main()
