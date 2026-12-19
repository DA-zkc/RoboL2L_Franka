"""Platform-specific console and hardware composition."""
import argparse
import importlib
import os
from pathlib import Path
from robol2l_deploy.common.files import ROOT
from experiment_player.core import Console
from experiment_player.server import Server, handler

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--data-dir", default=".robol2l")
    parser.add_argument("--runtime-factory", help="Optional installed module:function returning a real Runtime")
    parser.add_argument("--cap-station", help="Project-owned CAP station configuration (observation/planning only)")
    parser.add_argument("--motion-profile", help="Explicit local authorization and guarded scene for a single physical task")
    parser.add_argument('--hardware-station', help='Opt-in FR3 station for the modular hardware workbench')
    parser.add_argument('--robot-backend', choices=('panda_py','franky'), default='panda_py', help='Select one library before the physical experiment')
    parser.add_argument('--hardware-mock', action='store_true', help='Synthetic hardware workbench; no device access')
    parser.add_argument('--hardware-motion', action='store_true', help='Explicitly enable the installed hardware Runtime motion gate')
    args = parser.parse_args()
    if (args.hardware_station or args.hardware_mock) and (args.cap_station or args.runtime_factory or args.motion_profile):
        parser.error('Choose one installed station Runtime; legacy and hardware modes cannot coexist')
    if args.hardware_station and args.hardware_mock: parser.error('Choose physical or mock hardware')
    if args.hardware_motion and not (args.hardware_station or args.hardware_mock): parser.error('--hardware-motion requires a hardware station')
    if args.motion_profile and not args.cap_station:parser.error("--motion-profile requires --cap-station")
    factory = None
    if args.runtime_factory:
        module, name = args.runtime_factory.split(":", 1)
        factory = getattr(importlib.import_module(module), name)
    if args.cap_station:
        from robol2l_deploy.platforms.franka.cap.common import config
        from robol2l_deploy.platforms.franka.workcell import validate
        validate(config(args.cap_station))
        from robol2l_deploy.platforms.franka.cap.sdk import CapSDK
        from robol2l_deploy.platforms.franka.cap.runtime import FrankaRuntime
        factory = lambda config: FrankaRuntime(CapSDK(args.cap_station, motion_profile=args.motion_profile))
    model_settings=None
    if os.environ.get('ROBOL2L_MANAGED_SESSION'):
        model_settings=Path(args.data_dir).resolve().parent.parent/'model-settings.json'
    console = Console(args.data_dir, factory,model_settings_path=model_settings)
    sdk = None
    selected_handler = handler(console)
    if args.cap_station:
        from robol2l_deploy.platforms.franka.cap.sdk import CapSDK
        from robol2l_deploy.platforms.franka.cap.web import cap_handler
        sdk = CapSDK(args.cap_station)
        selected_handler = cap_handler(console, sdk)
    hardware = None
    if args.hardware_station or args.hardware_mock:
        from robol2l_deploy.runtime import StationRuntime
        from robol2l_deploy.web import hardware_handler
        if args.hardware_mock:
            from robol2l_deploy.adapters.mock import MockAdapter
            adapter = MockAdapter()
        else:
            from robol2l_deploy.platforms.franka.cap.sdk import CapSDK
            from robol2l_deploy.platforms.franka.adapters.fr3 import FR3Adapter
            adapter = FR3Adapter(CapSDK(args.hardware_station), backend=args.robot_backend)
        hardware = StationRuntime(adapter, Path(args.data_dir)/'hardware', allow_motion=args.hardware_motion)
        selected_handler = hardware_handler(selected_handler, hardware, model_config=lambda: console.snapshot()["config"],
            experiment_root=model_settings.parent if model_settings else Path(args.data_dir))
    server = Server(("127.0.0.1", args.port), selected_handler)
    print(f"Franka Player: http://127.0.0.1:{args.port} | hardware={'configured (motion disabled)' if args.hardware_station and not args.hardware_motion else 'mock' if args.hardware_mock else 'configured' if factory or hardware else 'not connected'}", flush=True)
    from robol2l_deploy.lifecycle import install_shutdown_handlers
    restore_signals = install_shutdown_handlers(server, lambda: hardware.close() if hardware else None)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        restore_signals()
        try:
            if hardware is not None:
                hardware.close()
        finally:
            server.server_close()
            try:
                console.shutdown()
            finally:
                if sdk is not None:
                    sdk.close()
