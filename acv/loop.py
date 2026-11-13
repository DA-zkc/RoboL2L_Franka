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
from . import task_family, review, v_metrics, retention
from .verifier import compare
from .evidence import FULL_TASK, task_files, access_contract, copy_verified
from .storage import sha256_file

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
    value = json.loads(read_ref_bytes(ref).decode("utf-8"))
    if isinstance(value, dict) and "original_task_dir" in value and "files" in value and not value.get("retention"):
        return retention.projection(ref, value)
    return value


def archive_player(folder, result):
    history = result["history"]
    source = Path(history["task_dir"]).resolve()
    archived = {}
    if history.get("history_policy") == FULL_TASK and set(task_files(source)) != set(history["files"]):
        raise ValueError("Player evidence file set changed while archiving")
    for name, sha in history["files"].items():
        path = source / name
        if Path(name).is_absolute() or ".." in Path(name).parts or path.is_symlink() or not path.resolve().is_relative_to(source):
            raise ValueError("history file escapes its Player task")
        archived[name] = copy_verified(path, Path(folder) / "files" / name, sha)
    manifest = {
        "task": history["task"], "original_task_dir": str(source), "files": archived,
        "ledger_head": history["ledger_head"], "summary": history["summary"],
        "metrics": result["metrics"]}
    if history.get("history_policy") == FULL_TASK:
        if set(task_files(source)) != set(history["files"]):
            raise ValueError("Player evidence file set changed while archiving")
        manifest["history_policy"] = FULL_TASK
    return _put(Path(folder) / "manifest.json", manifest)


def verify_manifest(ref):
    value = load_ref(ref)
    for item in value["files"].values():
        p = Path(item["path"])
        if p.is_symlink() or sha256_file(p) != item["sha256"]:
            raise ValueError("archived Player evidence changed: " + str(p))
    if value.get("history_policy") == FULL_TASK:
        actual = set(task_files(Path(ref["path"]).parent / "files"))
        expected = set(value["files"])
        allowed = expected | set(value.get("omitted_files", {}))
        if not expected <= actual <= allowed:
            raise ValueError("archived Player evidence file set changed")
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
            # Final decisions are durable before any raw evidence can be removed.
            # Serialize cleanup with all archive readers and resume after interruption.
            db.execute("BEGIN IMMEDIATE")
            for (payload,) in db.execute("SELECT state FROM branches"):
                state = json.loads(payload)
                if state.get("retention"):
                    retention.finish(self, state)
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
               (("max_rounds", MAX_ROUNDS), ("round_policy", "early_stop"),
                ("verifier_version", review.LEGACY))):
            raise ValueError("branch round policy differs from its frozen configuration")
        if state.get("verifier_version", review.LEGACY) not in {review.LEGACY, review.VERSION}:
            raise ValueError("unsupported frozen verifier version")
        return state

    def _save(self, db, state, event):
        retention.prepare(self, db, state)
        body = json.dumps(state, ensure_ascii=False)
        db.execute("UPDATE branches SET state=? WHERE id=?", (body, state["branch"]))
        db.execute("INSERT INTO events(branch,kind,payload) VALUES(?,?,?)",
                   (state["branch"], event, body))
        if state["phase"] == "accepted":
            self._auto_coach(db, state["branch"])
        return state

    def _auto_coach(self, db, branch):
        from .outer import MetaLoop
        outer = MetaLoop(self.root, player=self._player)
        outer.store = self
        outer.append_coach(db, branch)

    def _folder(self, branch, number):
        return self.root / "branches" / branch / f"round-{number:02d}"

    def _check_history(self, state):
        retention.validate_state(state)
        if state.get("verifier_version") == review.VERSION:
            read_ref_bytes(state["verifier_prompt"])
            read_ref_bytes(state["revision_prompt"])
        if state.get("family_ref"):
            task_family.validate(load_ref(state["family_ref"]), seeds=state["campaign"]["dev_seeds"])
        verified = set()
        for r in state["rounds"]:
            for key in ("baseline", "guided"):
                if key in r:
                    if Path(r[key]["path"]).with_name("retention.json").exists() and not state.get("retention"):
                        raise ValueError("active/full branch cannot use a compact manifest")
                    identity = (r[key]["path"], r[key]["sha256"])
                    if identity not in verified:
                        verify_manifest(r[key])
                        verified.add(identity)
            for key in ("candidate", "ac_request", "verdict", "v_request", "v_metrics"):
                if key in r:
                    value = load_ref(r[key])
                    if key == "ac_request":
                        for prompt in value["prompts"]:
                            read_ref_bytes(prompt)
            for ref in r.get("v_responses", []):
                load_ref(ref)
        if state.get("admission"):
            load_ref(state["admission"])
        if state.get("selection"):
            selection = load_ref(state["selection"])
            if (selection["best_round"] != state["best_round"] or
                    selection["round_verdicts"] != [r["verdict"] for r in state["rounds"]]):
                raise ValueError("final selection differs from branch history")

    def start(self, branch, family, ctx, model, effort, fixed_rounds=None, verifier_version=None):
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
                frozen = json.loads(row[0])
                version = frozen.get("verifier_version", review.LEGACY)
                if verifier_version is not None and verifier_version != version:
                    raise ValueError("branch already has a different frozen verifier")
                if "verifier_version" in frozen:
                    config["verifier_version"] = version
                if version == review.VERSION:
                    config["metric"] = "agent_review"
                if frozen != config:
                    raise ValueError("branch already exists with different inputs")
                state = self._state(db, branch)
                self._check_history(state)
                return state
            version = verifier_version or review.VERSION
            if version not in {review.LEGACY, review.VERSION}:
                raise ValueError("unsupported verifier version")
            config["verifier_version"] = version
            if version == review.VERSION:
                config["metric"] = "agent_review"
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
            state["retention_policy"] = retention.POLICY
            state["verifier_version"] = version
            if version == review.VERSION:
                state["verifier_prompt"] = _write(folder / "verifier/prompt.md",
                                                  (PACKAGE / "verifier-agent.md").read_bytes())
                state["revision_prompt"] = _write(folder / "verifier/ac-revision.md",
                                                  (PACKAGE / "revision-agent.md").read_bytes())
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
            revision_bytes = (read_ref_bytes(state["revision_prompt"])
                              if state.get("verifier_version") == review.VERSION
                              else (PACKAGE / "revision.md").read_bytes())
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
        if state.get("verifier_version") == review.VERSION:
            request["verifier_version"] = review.VERSION
        if len(state["rounds"]) > 1:
            previous = state["rounds"][-2]
            request.update(previous_guided=previous["guided"], previous_candidate=previous["candidate"],
                           previous_verdict=previous["verdict"],
                           parent_candidate_sha256=previous["candidate"]["sha256"],
                           required_revision_evidence=[r["baseline"]["sha256"], previous["guided"]["sha256"],
                                                       previous["candidate"]["sha256"]])
        if load_ref(r["baseline"]).get("history_policy") == FULL_TASK:
            manifests = [r["baseline"]] + [old["guided"] for old in state["rounds"][:-1]]
            request["evidence_access"] = access_contract(
                [Path(ref["path"]).parent / "files" for ref in manifests],
                scope="complete-player-task-artifacts", manifests=manifests)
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
        if state.get("verifier_version") == review.VERSION:
            verdict = load_ref(winner["verdict"])
            entry.update(method=review.VERSION, benefit_types=verdict["benefit_types"],
                         claim_scope=verdict["claim_scope"])
        if state.get("selection"):
            entry.update(selection=state["selection"], guided_ref=winner["guided"],
                         baseline_ref=winner["baseline"], evaluated_rounds=len(state["rounds"]))
        # Fixed-round selection is made only after the final round, even if an earlier candidate wins.
        entry_ref = _put(self._folder(branch, state["round"]) / "admission.json", entry)
        db.execute("INSERT INTO admissions VALUES(?,?,?)", (branch, winner["number"], json.dumps(entry_ref)))
        state.update(phase="accepted", admission=entry_ref)
        # The deterministic append Coach consumes this job in _save, in this same transaction.
        job = {"branch": branch, "phase": "coach_pending", "admission": entry_ref}
        db.execute("INSERT INTO meta_jobs(branch,state) VALUES(?,?)", (branch, json.dumps(job)))

    def _finish_fixed(self, db, state, agent_selection=None):
        winner, best_metrics = None, None
        if agent_selection is not None:
            winner = next((r for r in state["rounds"] if r["number"] == agent_selection["best_round"]), None)
        else:
            for r in state["rounds"]:
                verdict = load_ref(r["verdict"])
                if verdict["decision"] != "ACCEPT":
                    continue
                # Frozen legacy branches retain their original numerical ordering.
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
        if agent_selection is not None:
            selection.update(ranking="V selects among accepted candidates using the full evidence; no iteration-only ranking.",
                             reason=agent_selection["selection_reason"])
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
            if state["phase"] in {"accepted", "discarded", "verifier"} or (state["phase"] == "ac" and state["round"] > 1):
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
            r["guided"] = archive_player(folder / "guided", guided)
            if state.get("verifier_version") == review.VERSION:
                self._request_v(state)
                return self._save(db, state, "verifier.requested")
            return self._apply_verdict(db, state, compare(baseline["metrics"], guided["metrics"]))

    def _request_v(self, state):
        r = state["rounds"][-1]
        folder = self._folder(state["branch"], r["number"]) / "verifier"
        settings = state["campaign"]
        baseline, guided = (v_metrics.collect(load_ref(r[key]), settings["dev_seeds"], settings["unseen_seeds"])
                            for key in ("baseline", "guided"))
        measurements = {"schema_version": review.VERSION, "baseline": baseline, "guided": guided,
                        "paired_execution": v_metrics.paired_execution(baseline, guided),
                        "acceptance_blockers": review.hard_constraints(baseline, guided)}
        r["v_metrics"] = _put(folder / "metrics.json", measurements)
        sources = [("baseline", r["baseline"])] + [
            (f"round-{old['number']}/guided", old["guided"]) for old in state["rounds"]]
        evidence = {"metrics": r["v_metrics"]}
        for label, ref in sources:
            evidence[label] = ref
            evidence.update({label + "/" + name: item for name, item in load_ref(ref)["files"].items()})
        for old in state["rounds"]:
            label = f"round-{old['number']}"
            evidence[label + "/candidate"] = old["candidate"]
            for key in ("verdict", "v_metrics"):
                if key in old:
                    evidence[label + "/" + key] = old[key]
        access = access_contract([Path(ref["path"]).parent / "files" for _, ref in sources],
                                 scope="complete-player-task-artifacts", manifests=[ref for _, ref in sources])
        access["instructions"] = (
            "V may search, read and analyze the indexed evidence, including media, on demand. "
            "Inputs, guidance, candidates, Player records and the library are read-only. "
            "Grant write access only to the response file and scratch directory below. "
            "Do not grant orchestration commands, robot execution or library-writing tools. "
            "Only the coordinator submits this review and applies admission or revision. "
            "Report missing evidence; summaries are navigation aids, not substitutes for source evidence.")
        access["write_paths"] = [str(folder / "response.json"), str(folder / "scratch")]
        access["read_files"] = list(dict.fromkeys(
            [state["verifier_prompt"]["path"], str(folder / "request.json")]
            + [ref["path"] for ref in evidence.values()]))
        request = {"schema_version": 1, "role": "V", "verifier_version": review.VERSION,
                   "branch": state["branch"], "round": r["number"], "task": r["task"],
                   "prompt": state["verifier_prompt"], "metrics": r["v_metrics"],
                   "candidate": r["candidate"], "baseline": r["baseline"], "guided": r["guided"],
                   "prior_rounds": [{key: old[key] for key in
                                    ("number", "baseline", "guided", "candidate", "verdict", "v_metrics")
                                    if key in old} for old in state["rounds"][:-1]], "evidence": evidence,
                   "current_guided_evidence": [key for key in evidence if key.startswith(f"round-{r['number']}/guided/")],
                   "evidence_access": access, "response_path": str(folder / "response.json"),
                   "model_contract": {"model": state["model"], "reasoning_effort": state["effort"],
                                      "fresh_agent_session_required": True, "host_enforcement_required": True},
                   "selection_required": state.get("round_policy") == "fixed" and r["number"] == state["max_rounds"],
                   "accepted_rounds": [old["number"] for old in state["rounds"][:-1]
                                       if load_ref(old["verdict"])["decision"] == "ACCEPT"]}
        request["request_id"] = fingerprint(request)
        r["v_request"] = _put(folder / "request.json", request)
        state["phase"] = "verifier"

    def submit_verdict(self, branch, response):
        with self.transaction() as db:
            state = self._state(db, branch)
            self._check_history(state)
            if state.get("verifier_version") != review.VERSION:
                raise ValueError("this branch uses the frozen legacy verifier")
            if not isinstance(response, dict):
                raise ValueError("V response must be an object")
            # Replays can arrive after admission or after the next AC round was prepared.
            for old in state["rounds"]:
                for ref in old.get("v_responses", []):
                    if load_ref(ref) == response:
                        return state
            if state["phase"] != "verifier":
                raise ValueError("branch is not waiting for V")
            r = state["rounds"][-1]
            request, measurements = load_ref(r["v_request"]), load_ref(r["v_metrics"])
            review.validate_response(response, request, measurements)
            folder = self._folder(branch, r["number"])
            ref = _put(folder / "verifier/responses" / (fingerprint(response) + ".json"), response)
            r.setdefault("v_responses", []).append(ref)
            if response["decision"] == "INSUFFICIENT":
                return self._save(db, state, "verifier.insufficient")
            verdict = {**response, "criterion": "agent_review", "verifier_version": review.VERSION,
                       "improved": response["decision"] == "ACCEPT", "review_ref": ref,
                       "baseline": measurements["baseline"], "guided": measurements["guided"],
                       "metrics_ref": r["v_metrics"],
                       "claim_scope": "Observed benefits in the listed categories on this task only; "
                                      "learning_behavior does not establish outcome, cost or transfer gains."}
            return self._apply_verdict(db, state, verdict,
                                       response if request["selection_required"] else None)

    def _apply_verdict(self, db, state, verdict, agent_selection=None):
        r = state["rounds"][-1]
        verdict.update(branch=state["branch"], round=r["number"], task=r["task"],
                       candidate=r["candidate"], baseline_ref=r["baseline"], guided_ref=r["guided"])
        fixed = state.get("round_policy") == "fixed"
        if not fixed and verdict["decision"] == "ADJUST" and r["number"] == state["max_rounds"]:
            reason = ("Review rounds exhausted without an accepted benefit."
                      if state.get("verifier_version") == review.VERSION
                      else "Five total rounds exhausted without strict gain.")
            verdict.update(decision="REFUSED", reason=reason)
        r["verdict"] = _put(self._folder(state["branch"], r["number"]) / "verdict.json", verdict)
        if fixed:
            if r["number"] < state["max_rounds"]:
                self._next_round(state)
                event = "verifier." + verdict["decision"].lower() + ".continue"
            else:
                event = "verifier.selection." + self._finish_fixed(db, state, agent_selection).lower()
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

    def compact(self, branch):
        """Explicitly enroll a historical terminal branch; active work is never pruned."""
        with self.transaction() as db:
            state = self._state(db, branch)
            self._check_history(state)
            if state["phase"] not in retention.TERMINAL:
                raise ValueError("only a completed accepted/discarded branch can be compacted")
            if state.get("retention"):
                return state
            state["retention_policy"] = retention.POLICY
            return self._save(db, state, "archive.compacted")

    def archive(self, branch):
        """Complete current archive view: full while active, compact after terminal."""
        with self.transaction() as db:
            state = self._state(db, branch)
            self._check_history(state)
            rows = [{"round": r["number"], **{role: verify_manifest(r[role])
                    for role in ("baseline", "guided") if role in r}} for r in state["rounds"]]
            return {"state": state, "complete": True,
                    "mode": retention.POLICY if state.get("retention") else "full",
                    "rounds": rows}

    def evidence(self, branch, number, role, name):
        """Missing-by-policy is an explicit result, not corruption or a fake payload."""
        archive = self.archive(branch)
        row = next((r for r in archive["rounds"] if r["round"] == number), None)
        if row is None or role not in row:
            raise ValueError("unknown Player round/role")
        manifest = row[role]
        if name in manifest["files"]:
            return {"status": "available", "file": manifest["files"][name]}
        if name in manifest.get("omitted_files", {}):
            return {"status": "pruned", "original": manifest["omitted_files"][name],
                    "reason": retention.POLICY, "recoverability": "rerun, not original bytes"}
        return {"status": "not_recorded", "name": name}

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
            _put(destination / "archive-view.json", {
                "complete": True, "mode": retention.POLICY if state.get("retention") else "full",
                "rounds": [{"number": row["number"], **{role: verify_manifest(row[role])
                          for role in ("baseline", "guided") if role in row}} for row in state["rounds"]]})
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
