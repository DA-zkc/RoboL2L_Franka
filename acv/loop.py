"""Persistent A2A orchestration and admission outbox; no model/simulator dispatch.

SQLite serializes commands and atomically commits decisions/library admission.
Files are immutable, content-checked inputs; failed preparation leaves inspectable
artifacts rather than automatically re-running a Player.
"""
import hashlib
import json
import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from .tg1 import fingerprint
from . import task_family
from .verifier import compare

MAX_ROUNDS = 5
PACKAGE = Path(__file__).parent


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _bytes(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=False, indent=2) + "\n").encode()


def _write(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink():
        raise ValueError("artifact cannot be a symlink")
    if path.exists():
        if path.read_bytes() != data:
            raise ValueError("immutable artifact changed: " + str(path))
    else:
        with path.open("xb") as f:
            f.write(data)
            f.flush()
            import os
            os.fsync(f.fileno())
    return {"path": str(path.resolve()), "sha256": hashlib.sha256(data).hexdigest()}


def _put(path, value):
    return _write(path, _bytes(value))


def read_ref_bytes(ref):
    p = Path(ref["path"])
    if p.is_symlink():
        raise ValueError("archived artifact changed: " + str(p))
    data = p.read_bytes()
    if hashlib.sha256(data).hexdigest() != ref["sha256"]:
        raise ValueError("archived artifact changed: " + str(p))
    return data


def load_ref(ref):
    return json.loads(read_ref_bytes(ref).decode("utf-8"))


def archive_player(folder, result):
    history = result["history"]
    source = Path(history["task_dir"]).resolve()
    archived = {}
    for name, sha in history["files"].items():
        path = source / name
        if path.is_symlink() or not path.resolve().is_relative_to(source):
            raise ValueError("history file escapes its Player task")
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != sha:
            raise ValueError("Player evidence changed while archiving")
        archived[name] = _write(Path(folder) / "files" / name, data)
    return _put(Path(folder) / "manifest.json", {
        "task": history["task"], "original_task_dir": str(source), "files": archived,
        "ledger_head": history["ledger_head"], "summary": history["summary"],
        "metrics": result["metrics"]})


def verify_manifest(ref):
    value = load_ref(ref)
    for item in value["files"].values():
        p = Path(item["path"])
        if p.is_symlink() or hashlib.sha256(p.read_bytes()).hexdigest() != item["sha256"]:
            raise ValueError("archived Player evidence changed: " + str(p))
    return value


class BranchStore:
    def __init__(self, root, player=None):
        self.root = Path(root).resolve()
        self.db_path = self.root / "branches.sqlite3"
        self._player = player

    @property
    def player(self):
        if self._player is None:
            from .player_adapter import PlayerAdapter
            self._player = PlayerAdapter()
        return self._player

    @contextmanager
    def transaction(self, create=False):
        if create:
            self.root.mkdir(parents=True, exist_ok=True)
        elif not self.db_path.exists():
            raise ValueError("branch store does not exist")
        db = sqlite3.connect(self.db_path, timeout=30)
        db.execute("PRAGMA foreign_keys=ON")
        try:
            if create:
                db.executescript("""
                    CREATE TABLE IF NOT EXISTS branches(id TEXT PRIMARY KEY, config TEXT, state TEXT);
                    CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, branch TEXT, kind TEXT, payload TEXT);
                    CREATE TABLE IF NOT EXISTS admissions(branch TEXT PRIMARY KEY, round INTEGER, entry TEXT);
                    CREATE TABLE IF NOT EXISTS meta_jobs(seq INTEGER PRIMARY KEY AUTOINCREMENT, branch TEXT UNIQUE, state TEXT);
                    CREATE TABLE IF NOT EXISTS meta_revisions(version INTEGER PRIMARY KEY, entry TEXT);
                """)
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def _state(self, db, branch):
        row = db.execute("SELECT config,state FROM branches WHERE id=?", (branch,)).fetchone()
        if not row:
            raise ValueError("unknown branch")
        config, state = (json.loads(value) for value in row)
        if state.get("scheme") != "A2A":
            raise ValueError("Legacy A2B store: preserve it and start a new A2A store")
        if any(state.get(key, default) != config.get(key, default) for key, default in
               (("max_rounds", MAX_ROUNDS), ("round_policy", "early_stop"))):
            raise ValueError("branch round policy differs from its frozen configuration")
        return state

    def _save(self, db, state, event):
        body = json.dumps(state, ensure_ascii=False)
        db.execute("UPDATE branches SET state=? WHERE id=?", (body, state["branch"]))
        db.execute("INSERT INTO events(branch,kind,payload) VALUES(?,?,?)",
                   (state["branch"], event, body))
        return state

    def _folder(self, branch, number):
        return self.root / "branches" / branch / f"round-{number:02d}"

    def _check_history(self, state):
        if state.get("family_ref"):
            task_family.validate(load_ref(state["family_ref"]), seeds=state["campaign"]["dev_seeds"])
        for r in state["rounds"]:
            for key in ("baseline", "guided"):
                if key in r:
                    verify_manifest(r[key])
            for key in ("candidate", "ac_request", "verdict"):
                if key in r:
                    value = load_ref(r[key])
                    if key == "ac_request":
                        for prompt in value["prompts"]:
                            read_ref_bytes(prompt)
        if state.get("admission"):
            load_ref(state["admission"])
        if state.get("selection"):
            selection = load_ref(state["selection"])
            if (selection["best_round"] != state["best_round"] or
                    selection["round_verdicts"] != [r["verdict"] for r in state["rounds"]]):
                raise ValueError("final selection differs from branch history")

    def start(self, branch, family, ctx, model, effort, fixed_rounds=None):
        if fixed_rounds is not None and (type(fixed_rounds) is not int or not 1 <= fixed_rounds <= MAX_ROUNDS):
            raise ValueError("fixed_rounds must be an integer from 1 to 5")
        max_rounds = MAX_ROUNDS if fixed_rounds is None else fixed_rounds
        task_family.validate(family, task={k: ctx[k] for k in ("benchmark", "suite", "task_id")})
        if not re.fullmatch(r"[A-Za-z0-9_-]+", branch):
            raise ValueError("branch needs a safe identifier and nonempty family description")
        config = {"family": family, "context": ctx, "model": model, "effort": effort,
                  "max_rounds": max_rounds, "metric": "learning_iterations", "scheme": "A2A"}
        if fixed_rounds is not None:
            config["round_policy"] = "fixed"
        with self.transaction(create=True) as db:
            row = db.execute("SELECT config FROM branches WHERE id=?", (branch,)).fetchone()
            if row:
                if json.loads(row[0]) != config:
                    raise ValueError("branch already exists with different inputs")
                state = self._state(db, branch)
                self._check_history(state)
                return state
            folder = self._folder(branch, 1)
            ready = self.player.prepare(folder / "cycle", ctx, model, effort)
            task_family.validate(family, task=ready["task"], seeds=ready["settings"]["dev_seeds"])
            frozen_family = dict(family)
            frozen_family["registration_evidence"] = [
                _write(folder / "family-evidence" / str(i), Path(ref["path"]).read_bytes())
                for i, ref in enumerate(family["registration_evidence"])]
            task_family.validate(frozen_family, seeds=ready["settings"]["dev_seeds"])
            family_ref = _put(folder / "family.json", frozen_family)
            state = {"scheme": "A2A", "branch": branch, "family": family["id"], "family_ref": family_ref,
                     "source_task_id": family["source_task_id"], "phase": "baseline", "round": 1,
                     "max_rounds": max_rounds, "model": model, "effort": effort,
                     "template": ready["context"], "campaign": ready["settings"],
                     "rounds": [{"number": 1, "task": ready["task"], "context": ready["context"],
                                 "baseline_handoff": ready["handoff"]}], "tg_request": None}
            if fixed_rounds is not None:
                state["round_policy"] = "fixed"
            db.execute("INSERT INTO branches VALUES(?,?,?)", (branch, json.dumps(config), json.dumps(state)))
            return self._save(db, state, "branch.started")

    def baseline_ready(self, branch):
        with self.transaction() as db:
            state = self._state(db, branch)
            self._check_history(state)
            if state["phase"] == "ac":
                return state
            if state["phase"] != "baseline":
                raise ValueError("branch is not waiting for a baseline")
            r = state["rounds"][-1]
            folder = self._folder(branch, r["number"])
            result = self.player.baseline(folder / "cycle")
            if result["history"]["task"] != r["task"]:
                raise ValueError("baseline task mismatch")
            if result["metrics"]["final_trials"] != 15:
                raise ValueError("baseline must cover the full 15-seed family")
            r["baseline"] = archive_player(folder / "baseline", result)
            self._request_ac(state)
            return self._save(db, state, "baseline.archived_ac.requested")

    def _request_ac(self, state):
        branch = state["branch"]
        r = state["rounds"][-1]
        folder = self._folder(state["branch"], r["number"])
        frozen_prompt = self.player.ac_prompt(folder / "cycle")
        base_prompt = _write(folder / "ac/base-prompt.md", read_ref_bytes(frozen_prompt))
        if r["number"] == 1:
            revision_bytes = (PACKAGE / "revision.md").read_bytes()
        else:
            first_request = load_ref(state["rounds"][0]["ac_request"])
            revision_bytes = read_ref_bytes(first_request["prompts"][1])
        revision_prompt = _write(folder / "ac/revision.md", revision_bytes)
        request = {"schema_version": 1, "branch": branch, "round": r["number"],
                   "max_rounds": state["max_rounds"], "round_policy": state.get("round_policy", "early_stop"),
                   "scheme": "A2A", "family": state["family"], "family_contract": state["family_ref"], "task": r["task"],
                   "base_prompt_id": frozen_prompt["id"],
                   "prompts": [base_prompt, revision_prompt], "current_baseline": r["baseline"],
                   "prior_rounds": state["rounds"][:-1], "required_revision_evidence": []}
        if len(state["rounds"]) > 1:
            previous = state["rounds"][-2]
            request.update(previous_guided=previous["guided"], previous_candidate=previous["candidate"],
                           previous_verdict=previous["verdict"],
                           parent_candidate_sha256=previous["candidate"]["sha256"],
                           required_revision_evidence=[r["baseline"]["sha256"], previous["guided"]["sha256"],
                                                       previous["candidate"]["sha256"]])
        request["request_id"] = fingerprint(request)
        r["ac_request"] = _put(folder / "ac/request.json", request)
        state["phase"] = "ac"

    def submit_ac(self, branch, response, guided_run_root):
        with self.transaction() as db:
            state = self._state(db, branch)
            self._check_history(state)
            r = state["rounds"][-1]
            if state["phase"] not in {"ac", "guided"}:
                raise ValueError("branch is not waiting for an AC candidate")
            request = load_ref(r["ac_request"])
            if response.get("request_id") != request["request_id"]:
                raise ValueError("AC response is for another request")
            for ref in request["prompts"]:
                if hashlib.sha256(Path(ref["path"]).read_bytes()).hexdigest() != ref["sha256"]:
                    raise ValueError("frozen AC prompt changed")
            candidate = response["candidate"]
            self.player.validate_candidate(candidate)
            if r["number"] > 1:
                rev = candidate.get("revision", {})
                if rev.get("parent_candidate_sha256") != request["parent_candidate_sha256"]:
                    raise ValueError("AC revision must bind the previous candidate")
                if any(not rev.get(k) for k in ("failure_analysis", "changes")):
                    raise ValueError("AC revision must analyze the previous outcome and explain changes or justified retention")
                if not set(request["required_revision_evidence"]) <= set(rev.get("evidence", [])):
                    raise ValueError("AC revision must cite previous guided logs, previous AC, and the fixed baseline")
            folder = self._folder(branch, r["number"])
            candidate_ref = _put(folder / "ac/candidate.json", candidate)
            if state["phase"] == "guided":
                if candidate_ref != r["candidate"] or str(Path(guided_run_root).resolve()) != r["guided_run_root"]:
                    raise ValueError("changed AC handoff retry")
                return state
            requested_root = Path(guided_run_root).resolve()
            for old in [state["template"]["run_root"]] + [x.get("guided_run_root") for x in state["rounds"]]:
                if old and (requested_root.is_relative_to(Path(old)) or Path(old).is_relative_to(requested_root)):
                    raise ValueError("each guided Player requires a separate new workspace")
            handoff = self.player.stage(folder / "cycle", candidate_ref["path"], guided_run_root)
            r.update(candidate=candidate_ref, guided_handoff=handoff,
                     guided_run_root=str(Path(guided_run_root).resolve()))
            state["phase"] = "guided"
            return self._save(db, state, "candidate.sealed_guided.requested")

    def _next_round(self, state):
        branch = state["branch"]
        r = state["rounds"][-1]
        n = r["number"] + 1
        self.player.reuse_baseline(self._folder(branch, 1) / "cycle", self._folder(branch, n) / "cycle")
        state["rounds"].append({"number": n, "task": r["task"], "context": state["template"],
                                "baseline": state["rounds"][0]["baseline"]})
        state.update(round=n, phase="ac")
        self._request_ac(state)

    def _admit(self, db, state, winner):
        branch = state["branch"]
        entry = {"schema_version": 1, "branch": branch, "round": winner["number"],
                 "family": state["family"], "task": winner["task"], "candidate": winner["candidate"],
                 "guidance": load_ref(winner["candidate"])["guidance"], "verdict": winner["verdict"],
                 "history": state["rounds"], "method": "naive_v_A2A_1105",
                 "family_ref": state["family_ref"], "source_task_id": state["source_task_id"],
                 "claim_scope": "Within-task improvement only; no cross-task generality claim."}
        if state.get("selection"):
            entry.update(selection=state["selection"], guided_ref=winner["guided"],
                         baseline_ref=winner["baseline"], evaluated_rounds=len(state["rounds"]))
        # Fixed-round selection is made only after the final round, even if an earlier candidate wins.
        entry_ref = _put(self._folder(branch, state["round"]) / "admission.json", entry)
        db.execute("INSERT INTO admissions VALUES(?,?,?)", (branch, winner["number"], json.dumps(entry_ref)))
        state.update(phase="accepted", admission=entry_ref)
        # Durable outbox only: no Coach or TG is dispatched here.
        job = {"branch": branch, "phase": "coach_pending", "admission": entry_ref}
        db.execute("INSERT INTO meta_jobs(branch,state) VALUES(?,?)", (branch, json.dumps(job)))

    def _finish_fixed(self, db, state):
        winner, best_metrics = None, None
        for r in state["rounds"]:
            verdict = load_ref(r["verdict"])
            if verdict["decision"] != "ACCEPT":
                continue
            # Reuse V's ordering. Strict comparison leaves the earlier round as winner on ties.
            if winner is None or compare(best_metrics, verdict["guided"])["improved"]:
                winner, best_metrics = r, verdict["guided"]
        decision = "ACCEPT" if winner else "REFUSED"
        state["best_round"] = winner["number"] if winner else None
        selection = {"schema_version": 1, "branch": state["branch"], "round_policy": "fixed",
                     "max_rounds": state["max_rounds"], "evaluated_rounds": len(state["rounds"]),
                     "decision": decision, "best_round": state["best_round"],
                     "candidate": winner["candidate"] if winner else None,
                     "verdict": winner["verdict"] if winner else None,
                     "round_verdicts": [r["verdict"] for r in state["rounds"]],
                     "ranking": "Strict gain over baseline required; solved before exhausted; fewer solve iterations "
                                "or higher terminal success rate; earliest round on ties.",
                     "reason": "Best strictly improving candidate selected after all fixed rounds." if winner else
                               "All fixed rounds completed without strict gain over the original baseline."}
        state["selection"] = _put(self._folder(state["branch"], state["round"]) / "selection.json", selection)
        if winner:
            self._admit(db, state, winner)
        else:
            state["phase"] = "discarded"
        return decision

    def verify(self, branch):
        with self.transaction() as db:
            state = self._state(db, branch)
            self._check_history(state)
            if state["phase"] in {"accepted", "discarded"} or (state["phase"] == "ac" and state["round"] > 1):
                return state
            if state["phase"] != "guided":
                raise ValueError("branch is not waiting for the guided Player")
            r = state["rounds"][-1]
            folder = self._folder(branch, r["number"])
            # Recheck source baseline as well as immutable archives before comparing.
            baseline = self.player.baseline(folder / "cycle")
            baseline_ref = archive_player(self._folder(branch, 1) / "baseline", baseline)
            if baseline_ref != r["baseline"]:
                raise ValueError("baseline changed after AC input was sealed")
            guided = self.player.guided(folder / "cycle")
            if guided["history"]["task"] != r["task"]:
                raise ValueError("V may compare only the SAME task within a round")
            if baseline["metrics"]["final_trials"] != 15 or guided["metrics"]["final_trials"] != 15:
                raise ValueError("V requires full 15-seed task-family results")
            verdict = compare(baseline["metrics"], guided["metrics"])
            r["guided"] = archive_player(folder / "guided", guided)
            verdict.update(branch=branch, round=r["number"], task=r["task"],
                           candidate=r["candidate"], baseline_ref=r["baseline"], guided_ref=r["guided"])
            fixed = state.get("round_policy") == "fixed"
            if not fixed and verdict["decision"] == "ADJUST" and r["number"] == state["max_rounds"]:
                verdict.update(decision="REFUSED", reason="Five total rounds exhausted without strict gain.")
            r["verdict"] = _put(folder / "verdict.json", verdict)
            if fixed:
                if r["number"] < state["max_rounds"]:
                    self._next_round(state)
                    event = "verifier." + verdict["decision"].lower() + ".continue"
                else:
                    event = "verifier.selection." + self._finish_fixed(db, state).lower()
                return self._save(db, state, event)
            if verdict["decision"] == "ACCEPT":
                self._admit(db, state, r)
            elif verdict["decision"] == "REFUSED":
                state["phase"] = "discarded"
            else:
                self._next_round(state)
            return self._save(db, state, "verifier." + verdict["decision"].lower())

    def status(self, branch):
        with self.transaction() as db:
            state = self._state(db, branch)
            self._check_history(state)
            return state

    def library(self):
        with self.transaction() as db:
            entries = [load_ref(json.loads(row[0])) for row in db.execute("SELECT entry FROM admissions ORDER BY branch")]
            for entry in entries:
                self._check_history(self._state(db, entry["branch"]))
            return entries

    def export(self, branch, destination):
        """Export full branch files, current state, events and admission; never erase failures."""
        import shutil
        destination = Path(destination).resolve()
        if destination.exists() or destination.is_relative_to(self.root) or self.root.is_relative_to(destination):
            raise ValueError("export destination must be new and outside the store")
        with self.transaction() as db:
            state = self._state(db, branch)
            self._check_history(state)
            source = self.root / "branches" / branch
            destination.mkdir(parents=True)
            shutil.copytree(source, destination / "artifacts")
            _put(destination / "state.json", state)
            outer = db.execute("SELECT state FROM meta_jobs WHERE branch=?", (branch,)).fetchone()
            if outer:
                _put(destination / "outer-state.json", json.loads(outer[0]))
            rows = [{"id": i, "kind": k, "state": json.loads(v)} for i, k, v in
                    db.execute("SELECT id,kind,payload FROM events WHERE branch=? ORDER BY id", (branch,))]
            _put(destination / "events.json", rows)
            files = {str(p.resolve()): str(Path("artifacts") / p.relative_to(source))
                     for p in source.rglob("*") if p.is_file()}
            _put(destination / "path-map.json", files)
            return {"export": str(destination), "files": len(files), "phase": state["phase"]}
