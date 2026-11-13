"""A fake ASPIRE checkout and task directory for exercising the Player without a simulator."""
from __future__ import annotations

import json
import shutil
import stat
import tempfile
import unittest
from pathlib import Path

from player import context
from player.gate import record_post, record_pre_a, record_pre_b, run_version
from player.journal import Ledger

FAKE_CAP_HARNESS = r'''#!/usr/bin/env python3
"""Stands in for cap-harness. Behaviour is read from comments in the program:
   # PASS: 51,52      seeds that succeed
   # STDOUT: text     one line of program stdout (repeatable)
   # NO-RESULTS       exit 0 without producing anything (an interrupted launch)
   # EXIT: 3          exit code"""
import argparse, json, os, pathlib, re, sys

args = sys.argv[1:]
parser = argparse.ArgumentParser(allow_abbrev=False)
parser.add_argument("command", choices=("run", "run-batch"))
parser.add_argument("--seeds", nargs="+")
parser.add_argument("--seed", type=int)
parser.add_argument("--program", required=True)
parser.add_argument("--output-root", required=True)
parser.add_argument("--results-jsonl")
parser.add_argument("--workers", type=int)
parsed, other = parser.parse_known_args(args)
command = parsed.command


def opt(name):
    return getattr(parsed, name.removeprefix("--").replace("-", "_"))


def seeds(specs):
    if not specs:
        parser.error("run-batch requires --seeds")
    out = []
    for part in specs:
        if not re.fullmatch(r"[0-9]+(?:-[0-9]+)?", part):
            parser.error("seed tokens must be integers or inclusive ranges, not comma lists")
        a, _, b = part.partition("-")
        if int(a) > int(b or a):
            parser.error("seed range must be ascending")
        out += list(range(int(a), int(b or a) + 1))
    return out


wanted = seeds(opt("--seeds")) if command == "run-batch" else [opt("--seed")]
program = pathlib.Path(opt("--program")).read_text()
if "# NO-RESULTS" in program:
    sys.exit(0)
passing = set()
for m in re.finditer(r"# PASS: ([0-9, ]*)", program):
    passing |= {int(x) for x in m.group(1).replace(" ", "").split(",") if x}
stdout = "\n".join(re.findall(r"# STDOUT: (.*)", program))
out = pathlib.Path(opt("--output-root"))
rows = []
for seed in wanted:
    run_dir = out / f"{seed:04d}" / f"run-{os.getpid()}-{seed}"
    (run_dir / "source").mkdir(parents=True)
    ok = seed in passing
    reason = "task_succeeded" if ok else "step_limit"
    (run_dir / "outcome.json").write_text(json.dumps({"program_ok": True, "task_success": ok, "termination_reason": reason}))
    (run_dir / "source" / "program-result.json").write_text(json.dumps({"ok": True, "result": None, "stdout": stdout, "calls": []}))
    rows.append({"seed": seed, "ok": True, "program_ok": True, "task_success": ok, "termination_reason": reason,
                 "error": None, "run_dir": str(run_dir), "wall_s": 1.0})
if command == "run-batch":
    with open(opt("--results-jsonl"), "a") as handle:
        for row in rows:
            handle.write(json.dumps(row) + "\n")
    if "# NO-BATCH" not in program:
        workers = 999 if "# BAD-WORKERS" in program else parsed.workers
        (out / "batch.json").write_text(json.dumps({
            "workers": workers, "seeds": len(wanted), "results": rows, "missing": []}))
m = re.search(r"# EXIT: ([0-9]+)", program)
sys.exit(int(m.group(1)) if m else 0)
'''

FAKE_DISPATCH = r'''#!/usr/bin/env python3
import argparse, pathlib
p = argparse.ArgumentParser()
p.add_argument("role"); p.add_argument("--suite"); p.add_argument("--task-id"); p.add_argument("--gpu")
p.add_argument("--benchmark"); p.add_argument("--run-root"); p.add_argument("--out-dir"); p.add_argument("--append")
a = p.parse_args()
out = pathlib.Path(a.out_dir); out.mkdir(parents=True, exist_ok=True)
text = "OFFICIAL TEMPLATE " + a.role + "\n"
if a.role == "worker":
    text += "Keep the worker on the first seed in DEV_SEEDS until actual success.\n"
    text += "Follow task exploration, then save task_analysis.md.\n"
if a.append:
    text += pathlib.Path(a.append).read_text()
(out / f"{a.role}_{a.suite}_{a.task_id}.txt").write_text(text)
print(out / f"{a.role}_{a.suite}_{a.task_id}.txt")
'''

GOOD_PROGRAM = '''state = get_robot_state()
print("CHECKPOINT gap n=1")
{marker}
result = {{}}
'''

PRE_A = """## What I know
The scene has one target object and a fixture next to it.
## Approach
Reach from above, then place.
## Change from previous version
{change}
"""

POST_TEXT = """## What the results show
{shown}
## Verdicts
```json
{verdicts}
```
## Not predicted
none
## Root cause
{cause}
## Ablation decision
Skip: each main choice was isolated by an earlier pair of versions.
"""
DEFAULT_DECISION = "## Ablation decision\nSkip: each main choice was isolated by an earlier pair of versions.\n"


def risks_json(**override):
    risk = {"id": "R1", "risk": "the approach may clip the fixture edge",
            "prediction": "gap checkpoint reads below the clearance I assumed",
            "checkpoint": "gap", "cost": "free", "if_confirmed": "raise the approach height"}
    risk.update(override)
    return [risk]


def pre_b_text(risks=None):
    return "## Code review\nI re-read the program end to end.\n## Risks\n```json\n" + json.dumps(
        risks if risks is not None else risks_json()) + "\n```\n"


class PlayerCase(unittest.TestCase):
    seeds_dev = (51, 52, 53)
    seeds_unseen = (66, 67)

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="pl's ayer "))  # an apostrophe and a space, as in real checkouts
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.aspire = self.tmp / "ASPIRE"
        cap = self.aspire / ".venv-libero/bin/cap-harness"
        cap.parent.mkdir(parents=True)
        cap.write_text(FAKE_CAP_HARNESS)
        cap.chmod(cap.stat().st_mode | stat.S_IXUSR)
        scripts = self.aspire / ".claude/skills/iterative-debugging/scripts"
        scripts.mkdir(parents=True)
        (scripts / "dispatch.py").write_text(FAKE_DISPATCH)
        (scripts / "campaign.py").write_text(
            "def validate_skill_report(report, skills_dir=None, *, check_skill_files=True):\n    return []\n")
        for name in ("subagent-prompt.md", "verifier-prompt.md", "main-agent-prompt.md"):
            (self.aspire / ".claude/skills/iterative-debugging" / name).write_text("official " + name)
        (self.aspire / ".claude/skills/iterative-debugging/main-agent-prompt.md").write_text(
            "official main-agent-prompt.md\nKeep the worker on the first seed in DEV_SEEDS until actual success.\n")
        self.run_root = self.tmp / "run"
        self.run_root.mkdir()
        (self.run_root / "campaign.json").write_text(json.dumps(
            {"heldout_count": 5, "dev_seeds": list(self.seeds_dev), "unseen_seeds": list(self.seeds_unseen)}))
        self.task = self.run_root / "libero-pro/libero_goal_swap/task_3"
        for sub in ("code", "debug/explore", "debug/attempts", "debug/logs"):
            (self.task / sub).mkdir(parents=True)
        (self.task / "task_analysis.md").write_text("scene analysis")
        self.ctx = context.build(aspire_root=self.aspire, run_root=self.run_root, benchmark="libero-pro",
                                 suite="libero_goal_swap", task_id=3, gpu="0")
        self.ledger = Ledger(self.ctx.task_dir, self.ctx.meta)
        from player import skill_library
        skill_library.prepare(self.ctx)

    # --- helpers
    def program(self, name: str, marker: str = "# PASS: ", body: str | None = None) -> str:
        path = self.task / "code" / name
        path.write_text(body if body is not None else GOOD_PROGRAM.format(marker=marker))
        return f"code/{name}"

    def pre_a(self, version, targets="initial", based_on=("task_analysis.md",), change="first program"):
        return record_pre_a(self.ctx, self.ledger, version, targets, list(based_on), PRE_A.format(change=change))

    def pre_b(self, version, rel, risks=None):
        return record_pre_b(self.ctx, self.ledger, version, rel, pre_b_text(risks))

    def launch(self, version, rel=None):
        return run_version(self.ctx, self.ledger, version, rel)

    def evidence(self, version) -> str:
        from player.versions import layout, parse
        return layout(self.task, parse(version))["results"].relative_to(self.task).as_posix()

    def post(self, version, cause="none", verdict="hit", shown="results read", ids=("R1",), evidence=None,
             decision=DEFAULT_DECISION):
        verdicts = [{"id": i, "verdict": verdict, "evidence": [evidence or self.evidence(version)], "note": "checked against the results file"}
                    for i in ids]
        text = POST_TEXT.format(shown=shown, verdicts=json.dumps(verdicts), cause="see above")
        text = text.replace(DEFAULT_DECISION, decision or "")
        return record_post(self.ctx, self.ledger, version, cause, text)

    def full_cycle(self, version, rel, targets, passing, cause, change="fix", decision=DEFAULT_DECISION):
        self.pre_a(version, targets, change=change)
        self.pre_b(version, rel)
        self.launch(version, rel)
        return self.post(version, cause, decision=decision)
