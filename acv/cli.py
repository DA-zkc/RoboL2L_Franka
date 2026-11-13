"""Single-cycle and A2A loop CLI, with optional fixed-round evaluation."""
import argparse
import json
import sys
from pathlib import Path


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] != "loop":
        if argv == ["--help"]:
            print("Five-round workflow: python -m acv loop --help\n")
        from .campaign import main as cycle_main
        return cycle_main(argv)
    from .loop import BranchStore, MAX_ROUNDS, read_json
    from .outer import MetaLoop
    parser = argparse.ArgumentParser(description="A2A: read-only V review and at most five task-family AC rounds")
    parser.add_argument("--root", type=Path, required=True, help="private persistent store outside Player campaigns")
    subs = parser.add_subparsers(dest="command", required=True)
    for name in ("init", "baseline-ready", "submit-ac", "verify", "submit-verdict", "status", "archive", "compact", "evidence", "export", "coach-ready", "submit-coach", "outer-status", "tg-index", "tg-ready", "submit-tg", "deliver-family"):
        command = subs.add_parser(name)
        command.add_argument("--branch", required=True)
        if name == "init":
            command.add_argument("--family", type=Path, required=True, help="task_family_v1 JSON with 15 registered seeds")
            command.add_argument("--context", type=Path, required=True)
            command.add_argument("--model", required=True)
            command.add_argument("--effort", required=True)
            command.add_argument("--fixed-rounds", type=int, choices=range(1, MAX_ROUNDS + 1),
                                 help="evaluate exactly N AC candidates before selecting the best; default stops on first gain")
        if name == "submit-ac":
            command.add_argument("--response", type=Path, required=True)
            command.add_argument("--guided-run-root", type=Path, required=True)
        if name in {"submit-verdict", "submit-coach", "submit-tg", "deliver-family"}:
            command.add_argument("--response", type=Path, required=True)
        if name == "deliver-family":
            command.add_argument("--baseline-run-root", type=Path, required=True)
        if name == "tg-ready":
            command.add_argument("--catalog", type=Path, required=True)
            command.add_argument("--read-selection", type=Path, required=True, help="JSON list of Meta filenames chosen by TG")
        if name == "evidence":
            command.add_argument("--round", type=int, required=True)
            command.add_argument("--role", choices=("baseline", "guided"), required=True)
            command.add_argument("--name", required=True)
        if name == "export":
            command.add_argument("--destination", type=Path, required=True)
    subs.add_parser("library")
    args = parser.parse_args(argv[1:])
    store = BranchStore(args.root)
    try:
        if args.command == "init":
            result = store.start(args.branch, read_json(args.family), read_json(args.context), args.model, args.effort,
                                 fixed_rounds=args.fixed_rounds)
        elif args.command == "submit-ac":
            result = store.submit_ac(args.branch, read_json(args.response), args.guided_run_root)
        elif args.command == "submit-verdict":
            result = store.submit_verdict(args.branch, read_json(args.response))
        elif args.command in {"coach-ready", "outer-status", "tg-index"}:
            outer = MetaLoop(args.root)
            name = {"outer-status": "status"}.get(args.command, args.command.replace("-", "_"))
            result = getattr(outer, name)(args.branch)
        elif args.command in {"submit-coach", "submit-tg"}:
            result = getattr(MetaLoop(args.root), args.command.replace("-", "_"))(args.branch, read_json(args.response))
        elif args.command == "tg-ready":
            result = MetaLoop(args.root).tg_ready(args.branch, read_json(args.catalog), read_json(args.read_selection))
        elif args.command == "deliver-family":
            result = MetaLoop(args.root).deliver_family(args.branch, read_json(args.response), args.baseline_run_root)
        elif args.command == "evidence":
            result = store.evidence(args.branch, args.round, args.role, args.name)
        elif args.command == "export":
            result = store.export(args.branch, args.destination)
        elif args.command == "library":
            result = store.library()
        else:
            result = getattr(store, args.command.replace("-", "_"))(args.branch)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (ValueError, OSError, KeyError) as error:
        parser.exit(2, str(error) + "\n")


if __name__ == "__main__":
    raise SystemExit(main())
