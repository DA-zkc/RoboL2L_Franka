"""One explicitly authorized physical experiment; no automatic restart/resume."""
import argparse
from pathlib import Path
import threading
from uuid import uuid4
from robol2l_deploy.platforms.franka.cap.sdk import CapSDK
from experiment_player.core import Console
from experiment_player.server import Server,handler
from robol2l_deploy.platforms.franka.adapters.fr3 import FR3Adapter
from robol2l_deploy.runtime import StationRuntime
from robol2l_deploy.web import hardware_handler
from robol2l_deploy.physical import authorize, revoke
from robol2l_deploy.cap.official_agent import CodexPlanAgent
from robol2l_deploy.cap.session import CapController
from robol2l_deploy.cap.physical_task import PhysicalPickPlaceTask, PhysicalProbeTask


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--authorize-physical-task',action='store_true',required=True)
    parser.add_argument('--authorization',required=True)
    parser.add_argument('--station',required=True)
    parser.add_argument('--robot-backend',choices=('panda_py','franky'),default='panda_py')
    parser.add_argument('--codex-model',required=True)
    parser.add_argument('--codex-bin',default='codex')
    parser.add_argument('--port',type=int,default=8765)
    parser.add_argument('--output',default='.robol2l/physical-cap')
    parser.add_argument('--task',choices=('pick-place','probe'),default='pick-place')
    parser.add_argument('--probe-distance-m',type=float,choices=(.004,.02),default=.004)
    args=parser.parse_args()
    root=Path(args.output)/uuid4().hex;root.mkdir(parents=True)
    runtime=StationRuntime(FR3Adapter(CapSDK(args.station),backend=args.robot_backend),root/'hardware')
    console=Console(root/'console');cap=CapController(runtime)
    server=Server(('127.0.0.1',args.port),hardware_handler(handler(console),runtime,cap_controller=cap))
    try:
        # Acquire and validate live stationary RGB-D before enabling the session.
        runtime.get_observation()
        model=CodexPlanAgent(args.codex_model,executable=args.codex_bin)
        task=PhysicalProbeTask(args.probe_distance_m) if args.task=='probe' else PhysicalPickPlaceTask()
        authorize(runtime,task.context.task_name,args.authorization,
            probe_distance_m=args.probe_distance_m if args.task=='probe' else .004,
            require_probe=False)
        cap.start(model,task)
        def disable_after_session():
            cap.thread.join();revoke(runtime)
        threading.Thread(target=disable_after_session,daemon=True).start()
        print('Physical CaP session ('+args.robot_backend+'): '+str(root.resolve()),flush=True)
        print('Workbench: http://127.0.0.1:'+str(args.port)+'/hardware',flush=True)
        server.serve_forever()
    except KeyboardInterrupt:
        cap.pause()
        if cap.thread:cap.thread.join()
    finally:
        revoke(runtime);server.server_close();runtime.close();console.shutdown()


if __name__=='__main__':main()
