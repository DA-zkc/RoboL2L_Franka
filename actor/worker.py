"""A disposable CaP namespace with public tool proxies, no simulator access."""
import json
from pathlib import Path
import sys
from .wire import encode, decode


def main():
    from cap_harness.registry import ToolRegistry
    from cap_harness.runtime import ProgramExecutor
    setup = json.loads(sys.stdin.readline())
    names = setup["tools"]
    registry = ToolRegistry(public_extension_allowlist=[n for n in names if "." in n])

    def proxy(name):
        def call(*args, **kwargs):
            sys.__stdout__.write(json.dumps({"tool": name, "args": encode(args), "kwargs": encode(kwargs)}) + "\n")
            sys.__stdout__.flush()
            response = json.loads(sys.stdin.readline())
            if "error" in response:
                raise RuntimeError(response["error"])
            return decode(response["value"])
        return call

    for name in names:
        registry.register(proxy(name), name=name, layer="execution_proxy", capability="public_api", public=True)
    result = ProgramExecutor(registry).execute_program(Path(setup["program"]).read_text())
    sys.__stdout__.write(json.dumps({"done": True, "ok": result.ok, "result": encode(result.result),
                                   "stdout": result.stdout[-32000:], "stdout_truncated": len(result.stdout) > 32000,
                                   "error": encode(result.error)}) + "\n")
    sys.__stdout__.flush()


if __name__ == "__main__":
    main()
