"""Static checks of the program sandbox contract, run before a program is launched.

Every rule here is a fact about the harness, not about robots: the sandbox rejects a program,
or refuses all of its robot commands, and the whole sweep returns no information about the
task. The rules come from ASPIRE's own runtime (`cap_harness.runtime`) when that checkout is
importable; otherwise a vendored copy is used and the result says so.

What this cannot catch: errors that only appear while the program runs.
"""
from __future__ import annotations

import ast
import builtins
import hashlib
import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

# Constructors with an `embodiment` field whose default ("robosuite") every other adapter
# rejects at execution (so the rule is skipped for the robosuite benchmark itself); the value is the positional index at which embodiment would be given.
EMBODIMENT_POSITION = {"ArmCommand": 4, "Trajectory": 9, "SynchronizedTrajectory": 8}

_VENDORED = {
    "forbidden_nodes": (
        "AsyncFunctionDef", "Await", "ClassDef", "Delete", "Global", "ImportFrom", "Nonlocal", "With",
    ),
    "allowed_imports": ("math",),
    "safe_builtins": (
        "__import__", "Exception", "ValueError", "TypeError", "abs", "all", "any", "bool", "dict",
        "enumerate", "float", "int", "len", "list", "max", "min", "print", "range", "reversed",
        "round", "set", "sorted", "str", "sum", "tuple", "zip",
    ),
    "constructors": (
        "ArmCommand", "MotionStrategy", "Pose", "RobotAction", "SynchronizedTrajectory", "Trajectory",
    ),
}


@dataclass(frozen=True)
class Rules:
    source: str  # "aspire-runtime" | "vendored"
    forbidden_nodes: tuple
    allowed_imports: frozenset
    safe_builtins: frozenset
    constructors: frozenset
    validator: object = None


@lru_cache(maxsize=8)
def load_rules(aspire_root: str | None = None) -> Rules:
    if aspire_root:
        src = str(Path(aspire_root) / "src")
        if (Path(src) / "cap_harness" / "runtime.py").is_file():
            added = src not in sys.path
            if added:
                sys.path.insert(0, src)
            try:
                from cap_harness import runtime  # type: ignore

                validator = runtime._ProgramValidator
                return Rules(
                    source="aspire-runtime",
                    forbidden_nodes=tuple(c.__name__ for c in validator._forbidden_nodes),
                    allowed_imports=frozenset(runtime.ALLOWED_IMPORTS),
                    safe_builtins=frozenset(runtime._SAFE_BUILTINS),
                    constructors=frozenset(runtime._SAFE_CONSTRUCTORS),
                    validator=validator,
                )
            except Exception:  # missing dependency or a changed private name: fall back, say so
                pass
            finally:
                if added and src in sys.path:
                    sys.path.remove(src)
    return Rules(
        source="vendored",
        forbidden_nodes=_VENDORED["forbidden_nodes"],
        allowed_imports=frozenset(_VENDORED["allowed_imports"]),
        safe_builtins=frozenset(_VENDORED["safe_builtins"]),
        constructors=frozenset(_VENDORED["constructors"]),
    )


_HINTS = {
    "Global": "keep mutable state in a dict or list and mutate that",
    "ImportFrom": "only `import math` is allowed",
    "With": "context managers are not available",
    "ClassDef": "use functions and dicts",
}


def _bound_names(tree: ast.AST) -> set[str]:
    bound: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            bound.add(node.id)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            bound.add(node.name)
            args = node.args
            for a in [*args.posonlyargs, *args.args, *args.kwonlyargs]:
                bound.add(a.arg)
            for a in (args.vararg, args.kwarg):
                if a:
                    bound.add(a.arg)
        elif isinstance(node, ast.Lambda):
            args = node.args
            for a in [*args.posonlyargs, *args.args, *args.kwonlyargs]:
                bound.add(a.arg)
            for a in (args.vararg, args.kwarg):
                if a:
                    bound.add(a.arg)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            bound.add(node.name)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                bound.add((alias.asname or alias.name).split(".")[0])
    return bound


def lint_source(source: str, rules: Rules, check_embodiment: bool = True) -> list[str]:
    try:
        tree = ast.parse(source, mode="exec")
    except SyntaxError as exc:
        return [f"line {exc.lineno}: syntax error: {exc.msg}"]
    problems: list[tuple[int, str]] = []
    forbidden = tuple(getattr(ast, name) for name in rules.forbidden_nodes if hasattr(ast, name))
    bound = _bound_names(tree)
    builtin_names = set(dir(builtins))
    for node in ast.walk(tree):
        line = getattr(node, "lineno", 0)
        if isinstance(node, forbidden):
            name = type(node).__name__
            hint = f" ({_HINTS[name]})" if name in _HINTS else ""
            problems.append((line, f"{name} is not allowed in generated programs{hint}"))
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name not in rules.allowed_imports or alias.asname is not None:
                    problems.append(
                        (line, f"import of {alias.name!r} is not allowed; only "
                               f"{sorted(rules.allowed_imports)} may be imported, without aliasing")
                    )
        elif isinstance(node, ast.Attribute) and node.attr.startswith("_"):
            problems.append((line, f"private or dunder attribute access `.{node.attr}` is not allowed"))
        elif isinstance(node, ast.Name):
            if node.id.startswith("_"):
                problems.append((line, f"names beginning with an underscore (`{node.id}`) are not allowed"))
            elif (
                isinstance(node.ctx, ast.Load)
                and node.id in builtin_names
                and node.id not in rules.safe_builtins
                and node.id not in bound
                and node.id not in rules.constructors
            ):
                problems.append(
                    (line, f"`{node.id}` is not in the sandbox builtin whitelist and would raise NameError; "
                           f"available: {', '.join(sorted(n for n in rules.safe_builtins if not n.startswith('_')))}")
                )
        elif (check_embodiment and isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
              and node.func.id in EMBODIMENT_POSITION):
            name = node.func.id
            given = any(k.arg == "embodiment" for k in node.keywords)
            starred = any(k.arg is None for k in node.keywords) or any(isinstance(a, ast.Starred) for a in node.args)
            if not given and not starred and len(node.args) < EMBODIMENT_POSITION[name]:
                problems.append(
                    (line, f"{name}(...) without embodiment=: the default 'robosuite' is rejected by every "
                           f"other adapter and no robot command executes; pass embodiment=get_robot_state().embodiment")
                )
    if rules.validator is not None and not problems:
        try:  # the harness's own validator has the last word; a disagreement means these rules drifted
            rules.validator().visit(tree)
        except ValueError as exc:
            problems.append((0, f"harness validator: {exc}"))
    seen: set[str] = set()
    ordered: list[str] = []
    for line, message in sorted(problems):
        text = f"line {line}: {message}" if line else message
        if text not in seen:
            seen.add(text)
            ordered.append(text)
    return ordered


@dataclass(frozen=True)
class LintResult:
    ok: bool
    problems: tuple
    rules_source: str
    sha256: str


def lint_file(path, aspire_root=None, benchmark: str | None = None) -> LintResult:
    path = Path(path)
    data = path.read_bytes()
    rules = load_rules(str(aspire_root) if aspire_root else None)
    try:
        source = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        return LintResult(False, (f"not valid UTF-8: {exc}",), rules.source, hashlib.sha256(data).hexdigest())
    # On the robosuite benchmark the default embodiment ('robosuite') is the right one.
    problems = tuple(lint_source(source, rules, check_embodiment=benchmark != "robosuite"))
    return LintResult(not problems, problems, rules.source, hashlib.sha256(data).hexdigest())
