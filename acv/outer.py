"""Durable AC admission -> Coach -> Meta -> three-stage TG -> next A2A family.

Model calls and native environment execution use the existing host. Requests,
responses and build delivery are real persisted protocol states, never fake work.
"""
import json
import hashlib
import re
from pathlib import Path

from .loop import BranchStore, PACKAGE, _put, _write, load_ref
from .tg1 import fingerprint
from .task_family import FAMILY_CONTRACT, validate as validate_family
from .tg_upstream.curriculum_contracts import validate_stage_output

STAGES = ("coverage", "propose", "select")


class MetaLoop:
    def __init__(self, root, player=None):
        self.store = BranchStore(root, player=player)

    def _job(self, db, branch, active=False):
        row = db.execute("SELECT seq,state FROM meta_jobs WHERE branch=?", (branch,)).fetchone()
        if not row:
            raise ValueError("no admission-triggered C job for this branch")
        job = json.loads(row[1])
        if active:
            for seq, raw in db.execute("SELECT seq,state FROM meta_jobs ORDER BY seq"):
                if seq >= row[0]:
                    break
                if json.loads(raw)["phase"] not in {"stopped", "launched"}:
                    raise ValueError("finish the previous admission's C/TG decision first")
        self.store._check_history(self.store._state(db, branch))
        for key in ("admission", "coach_request", "coach_response", "meta", "snapshot", "request", "build_request", "build_delivery"):
            if job.get(key):
                load_ref(job[key])
        for ref in job.get("outputs", {}).values():
            load_ref(ref)
        for key in ("coach_request", "request", "build_request"):
            if job.get(key):
                prompt = load_ref(job[key])["prompt"]
                path = Path(prompt["path"])
                if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest() != prompt["sha256"]:
                    raise ValueError("frozen role prompt changed")
        if job.get("meta"):
            for ref in load_ref(job["meta"])["document_files"].values():
                if Path(ref["path"]).read_bytes() != load_ref(job["meta"])["documents"][Path(ref["path"]).name].encode():
                    raise ValueError("Meta document changed")
        return job

    def _save(self, db, job, event):
        raw = json.dumps(job, ensure_ascii=False)
        db.execute("UPDATE meta_jobs SET state=? WHERE branch=?", (raw, job["branch"]))
        db.execute("INSERT INTO events(branch,kind,payload) VALUES(?,?,?)", (job["branch"], event, raw))
        return job

    def _folder(self, branch):
        return self.store.root / "branches" / branch / "outer"

    def status(self, branch):
        with self.store.transaction() as db:
            return self._job(db, branch)

    def append_coach(self, db, branch):
        """Publish a deterministic append in the caller's admission transaction."""
        # Do not leapfrog an older external/manual Coach that has not published.
        for raw, in db.execute("SELECT state FROM meta_jobs WHERE seq < "
                               "(SELECT seq FROM meta_jobs WHERE branch=?) ORDER BY seq", (branch,)):
            if not json.loads(raw).get("meta"):
                raise ValueError("publish the previous admission's pending Coach first")
        job = self._coach_ready(db, branch, active=False)
        if job["phase"] != "coach":
            return job
        req = load_ref(job["coach_request"])
        previous = req["previous_meta"] or {}
        docs = dict(previous.get("documents", {}))
        entry = load_ref(job["admission"])
        task_goal = load_ref(entry["family_ref"])["goal"]
        sources = list(previous.get("source_entry_ids", []))
        if branch in sources:
            raise ValueError("admission already present in previous Meta")
        # No interpretation, deduplication or cross-task generalization.
        filename = "append-coach.md"
        section = ("\n\n## Accepted AC: " + branch + "\n\n"
                   + "### Original task goal\n\n" + task_goal + "\n\n"
                   + "Source task: " + str(entry["source_task_id"]) + "\n\n"
                   + "Selected round: " + str(entry["round"]) + "\n\n"
                   + "Claim scope: " + entry["claim_scope"] + "\n\n"
                   + "### Strategic\n\n" + entry["guidance"]["strategic"] + "\n\n"
                   + "### Tactical\n\n" + entry["guidance"]["tactical"] + "\n\n"
                   + "### Provenance\n\n~~~json\n"
                   + json.dumps({k: entry[k] for k in ("candidate", "verdict", "family_ref")},
                                ensure_ascii=False, sort_keys=True, indent=2)
                   + "\n~~~\n\nAppended verbatim; conflicts and cross-task transfer are not evaluated.\n")
        docs[filename] = docs.get(filename, "# Accepted AC append log\n") + section
        return self._submit_coach(db, branch, {
            "request_id": req["request_id"], "documents": docs,
            "source_entry_ids": sources + [branch],
            "change_summary": "Append accepted AC " + branch + " verbatim; preserve all previous documents.",
            "unresolved_conflicts": list(previous.get("unresolved_conflicts", [])),
            "coach_mode": "append-v1", "conflict_review": "not_performed",
        }, active=False)

    def coach_ready(self, branch):
        with self.store.transaction() as db:
            return self._coach_ready(db, branch)

    def _coach_ready(self, db, branch, active=True):
        job = self._job(db, branch, active=active)
        if job["phase"] != "coach_pending":
            return job
        entries = {}
        for name, ref in db.execute("SELECT branch,entry FROM admissions ORDER BY branch"):
            self.store._check_history(self.store._state(db, name))
            entries[name] = {"ref": json.loads(ref), "entry": load_ref(json.loads(ref))}
            state = self.store._state(db, name)
            if state.get("retention"):
                from .retention import available_reference
                entries[name]["archive_views"] = [
                    {"round": row["number"], **{role: available_reference(row[role])
                     for role in ("baseline", "guided") if role in row}}
                    for row in state["rounds"]]
        row = db.execute("SELECT entry FROM meta_revisions ORDER BY version DESC LIMIT 1").fetchone()
        previous = load_ref(json.loads(row[0])) if row else None
        folder = self._folder(branch)
        prompt = _write(folder / "coach/prompt.md", (PACKAGE / "outer_prompts/coach.md").read_bytes())
        request = {"role": "C", "admission": job["admission"], "trigger_entry_id": branch,
                   "ac_library": entries, "previous_meta": previous, "prompt": prompt}
        request["request_id"] = fingerprint(request)
        job.update(phase="coach", coach_request=_put(folder / "coach/request.json", request))
        return self._save(db, job, "coach.requested")

    def submit_coach(self, branch, response):
        with self.store.transaction() as db:
            return self._submit_coach(db, branch, response)

    def _submit_coach(self, db, branch, response, active=True):
        job = self._job(db, branch, active=active)
        if job.get("coach_response"):
            if load_ref(job["coach_response"]) != response:
                raise ValueError("changed Coach response replay")
            return job
        if job["phase"] != "coach":
            raise ValueError("Coach request is not ready")
        req = load_ref(job["coach_request"])
        if response.get("request_id") != req["request_id"]:
            raise ValueError("Coach response request mismatch")
        docs, sources = response.get("documents"), response.get("source_entry_ids")
        if not isinstance(docs, dict) or not docs or any(
                not re.fullmatch(r"[A-Za-z0-9_-]+\.md", name) or not isinstance(body, str) or not body.strip()
                for name, body in docs.items()):
            raise ValueError("Meta requires nonempty Markdown documents with plain filenames")
        if not isinstance(sources, list) or not all(isinstance(s, str) for s in sources) or len(sources) != len(set(sources)):
            raise ValueError("Meta needs unique source_entry_ids")
        if branch not in sources or not set(sources) <= set(req["ac_library"]):
            raise ValueError("Meta must cite the triggering admission and only accepted sources")
        if not isinstance(response.get("change_summary"), str) or not response["change_summary"].strip() or not isinstance(response.get("unresolved_conflicts"), list):
            raise ValueError("Meta needs change_summary and explicit unresolved_conflicts")
        previous = req["previous_meta"]
        if previous:
            for old, current, removal in ((previous["documents"], docs, "removed_documents"),
                                          (previous["source_entry_ids"], sources, "removed_sources")):
                explanations = response.get(removal, {})
                if any(not isinstance(explanations.get(k), str) or not explanations[k].strip() for k in set(old)-set(current)):
                    raise ValueError("explain each removed Meta document/source")
        version = db.execute("SELECT COALESCE(MAX(version),0)+1 FROM meta_revisions").fetchone()[0]
        if previous and previous["version"] != version-1:
            raise ValueError("stale Coach parent revision")
        folder = self._folder(branch) / "meta"
        files = {name: _write(folder / name, body.encode()) for name, body in docs.items()}
        value = {**response, "version": version, "parent_version": version-1 or None,
                 "trigger_entry_id": branch, "document_files": files, "source_entries": {
                     name: req["ac_library"][name]["ref"] for name in sources}}
        job.update(phase="tg_pending", coach_response=_put(folder / "coach-response.json", response),
                   meta=_put(folder / "revision.json", value))
        db.execute("INSERT INTO meta_revisions VALUES(?,?)", (version, json.dumps(job["meta"])))
        return self._save(db, job, "meta.published_tg.pending")

    def _records(self, db):
        ac, feedback, history, registry = [], [], [], {}
        for (raw,) in db.execute("SELECT state FROM branches ORDER BY id"):
            state = json.loads(raw)
            if state.get("scheme") != "A2A":
                continue
            self.store._check_history(state)
            family = load_ref(state["family_ref"])
            branch = state["branch"]
            history.append({"id": "history:"+branch, "source_task_id": state["source_task_id"],
                            "loop_id": branch, "goal": family["goal"], "status": state["phase"],
                            "category": family["task_type"], "initial_conditions": ["Fixed 15-seed pose family"],
                            "interaction_structure": [family["goal"]], "feedback_refs": [
                                "v:"+branch+":"+str(r["number"]) for r in state["rounds"] if "verdict" in r]})
            for r in state["rounds"]:
                if "candidate" not in r:
                    continue
                candidate = load_ref(r["candidate"])
                verdict = load_ref(r["verdict"]) if "verdict" in r else None
                cid = "ac:"+branch+":"+str(r["number"])
                trace_id = "trace:"+branch+":"+str(r["number"])
                registry[trace_id] = {"kind": "trace_refs", "uri": r["candidate"]["path"], "sha256": r["candidate"]["sha256"]}
                status = "unverified" if not verdict else ("accepted" if verdict["decision"] == "ACCEPT" else "refused")
                ac.append({"id": cid, "loop_id": branch, "source_task_id": state["source_task_id"],
                           "meta_type": "both", "summary": "Strategic: "+candidate["guidance"]["strategic"]+"\nTactical: "+candidate["guidance"]["tactical"],
                           "verification_status": status, "applicability": [json.dumps(candidate.get("audit"), ensure_ascii=False)],
                           "limitations": ["Source-family evidence only"], "counterexamples": [], "unresolved_questions": [],
                           "evidence_refs": [trace_id], "supersedes_id": None if r["number"] == 1 else "ac:"+branch+":"+str(r["number"]-1)})
                if verdict:
                    feedback.append({"id": "v:"+branch+":"+str(r["number"]), "loop_id": branch,
                                     "variant_id": family["id"],
                                     "decision": verdict["decision"], "reason": verdict["reason"], "guidance_used": None,
                                     "learning_effect_summary": json.dumps({k: verdict[k] for k in ("criterion", "baseline", "guided")}),
                                     "cost_summary": "Learning iterations are reported above; physical/token costs not inferred.",
                                     "failure_kind": "none" if verdict["improved"] else "learning",
                                     "evidence_refs": [trace_id]})
                    if verdict.get("verifier_version") == "agent-v1":
                        feedback[-1].update(
                            review_feedback=verdict["feedback"], benefit_types=verdict["benefit_types"],
                            claim_scope=verdict["claim_scope"],
                            cost_summary=json.dumps({role: verdict[role]["costs"]
                                                     for role in ("baseline", "guided")}),
                            failure_kind="none" if verdict["improved"] else "review_not_accepted")
                    registry["verdict:"+branch+":"+str(r["number"])] = {"kind": "trace_refs", "uri": r["verdict"]["path"], "sha256": r["verdict"]["sha256"]}
                    feedback[-1]["evidence_refs"].append("verdict:"+branch+":"+str(r["number"]))
        for kind, rows in (("ac_experiences", ac), ("feedback_summaries", feedback), ("historical_tasks", history)):
            for row in rows:
                registry[row["id"]] = {"kind": kind}
        return ac, feedback, history, registry

    def tg_index(self, branch):
        with self.store.transaction() as db:
            job = self._job(db, branch, active=True)
            if not job.get("meta"):
                raise ValueError("TG waits for C publication")
            meta = load_ref(job["meta"])
            ac, feedback, history, registry = self._records(db)
            index = {"meta_version": meta["version"], "meta_documents": list(meta["documents"]),
                     "record_index": registry, "selection": "Pass meta_documents to tg-ready; all AC/V summaries and task history remain visible."}
            db.execute("INSERT INTO events(branch,kind,payload) VALUES(?,?,?)", (branch, "tg.index_read", json.dumps(index)))
            return index

    def tg_ready(self, branch, catalog, meta_documents):
        """Bind caller-selected Meta docs plus the upstream summary input shape."""
        with self.store.transaction() as db:
            job = self._job(db, branch, active=True)
            if job["phase"] not in {"tg_pending", "waiting"}:
                if job.get("snapshot"):
                    snap = load_ref(job["snapshot"])
                    if snap["task_space"] == catalog and list(snap["meta_documents"]) == meta_documents:
                        return job
                raise ValueError("TG already bound different inputs or is not ready")
            if not isinstance(catalog, list) or not catalog or any(not isinstance(c, dict) or not c.get("id") or not c.get("original_goal") for c in catalog):
                raise ValueError("TG requires the canonical catalog with id and original_goal")
            ids = [c["id"] for c in catalog]
            if len(ids) != len(set(ids)):
                raise ValueError("duplicate catalog source")
            meta = load_ref(job["meta"])
            if not isinstance(meta_documents, list) or len(set(meta_documents)) != len(meta_documents) or not set(meta_documents) <= set(meta["documents"]):
                raise ValueError("select existing Meta documents explicitly (empty is allowed)")
            ac, feedback, history, registry = self._records(db)
            for row in history:
                c = next((c for c in catalog if c["id"] == row["source_task_id"]), None)
                if not c or c["original_goal"] != row["goal"]:
                    raise ValueError("catalog must preserve the canonical goal of practiced tasks")
            for c in catalog:
                if c["id"] in registry:
                    raise ValueError("catalog ID collides with evidence")
                registry[c["id"]] = {"kind": "source_task"}
            selected_docs = {name: {"id": "meta:"+str(meta["version"])+":"+name, "text": meta["documents"][name],
                                    "ref": meta["document_files"][name], "source_entry_ids": meta["source_entry_ids"]}
                             for name in meta_documents}
            registry.update({doc["id"]: {"kind": "meta", "version": meta["version"]} for doc in selected_docs.values()})
            snapshot = {"research_contract": {"objective": "Collect valuable Strategic/Tactical learning experience, updating Meta after every admission.",
                         "candidate_limit": 5, "selection_limit": 1, "max_active_loops": 1, "token_budget": None},
                        "task_space": catalog, "ac_experiences": ac, "feedback_summaries": feedback,
                        "task_history": {"historical_tasks": history, "practiced_sources": [r["source_task_id"] for r in history]},
                        "excluded_sources": [r["source_task_id"] for r in history], "registry": registry,
                        "meta_documents": selected_docs, "family_contract": FAMILY_CONTRACT, "cold_start": not bool(ac)}
            snapshot["snapshot_id"] = fingerprint(snapshot)
            attempt = job.get("attempt", 0) + 1
            folder = self._folder(branch) / f"tg-{attempt:02d}"
            job.update(attempt=attempt, outputs={}, phase="coverage", snapshot=_put(folder / "snapshot.json", snapshot))
            self._request(job, "coverage")
            return self._save(db, job, "tg.read_selection_and_coverage.requested")

    def _request(self, job, stage):
        snapshot = load_ref(job["snapshot"])
        values = dict(snapshot)
        if "coverage" in job["outputs"]:
            values["coverage_analysis"] = load_ref(job["outputs"]["coverage"])["result"]
        if "propose" in job["outputs"]:
            values["task_candidates"] = load_ref(job["outputs"]["propose"])["result"]
        template = (PACKAGE / "outer_prompts" / (stage+".md")).read_text(encoding="utf-8")
        pattern = re.compile(r"\{("+"|".join(values)+r")\}")
        rendered = pattern.sub(lambda m: json.dumps(values[m.group(1)], ensure_ascii=False), template)
        folder = self._folder(job["branch"]) / f"tg-{job['attempt']:02d}" / stage
        prompt = _write(folder / "prompt.md", rendered.encode())
        request = {"stage": stage, "snapshot": job["snapshot"], "prompt": prompt,
                   "prior_outputs": job["outputs"], "output": {"request_id": "this request ID", "result": "upstream stage JSON"}}
        request["request_id"] = fingerprint(request)
        job.update(phase=stage, request=_put(folder / "request.json", request))

    def submit_tg(self, branch, response):
        with self.store.transaction() as db:
            job = self._job(db, branch, active=True)
            for ref in job.get("outputs", {}).values():
                if load_ref(ref) == response:
                    return job
            stage = job["phase"]
            if stage not in STAGES:
                raise ValueError("TG is not awaiting a stage response")
            req, snapshot = load_ref(job["request"]), load_ref(job["snapshot"])
            if response.get("request_id") != req["request_id"]:
                raise ValueError("TG response request mismatch")
            upstream = {key: load_ref(ref)["result"] for key, ref in job["outputs"].items()}
            result = validate_stage_output(stage, response.get("result"), snapshot, upstream)
            folder = self._folder(branch) / f"tg-{job['attempt']:02d}"
            job["outputs"][stage] = _put(folder / stage / "response.json", response)
            if result["status"] in {"insufficient_information", "cold_start"}:
                job.update(phase="waiting", reason=result.get("missing_information", result.get("limitations", [])))
            elif stage != "select":
                self._request(job, STAGES[STAGES.index(stage)+1])
            elif result["status"] == "no_selection":
                job.update(phase="stopped", stop_reason=result["unfilled_reason"], stop_decision=job["outputs"][stage])
            else:
                selected = result["selected"][0]
                source = next(c for c in snapshot["task_space"] if c["id"] == selected["source_task_id"])
                # Recheck current sources before reserving the single next family.
                _, _, history, _ = self._records(db)
                if source["id"] in {r["source_task_id"] for r in history}:
                    raise ValueError("selected source is already practiced or allocated")
                request = {"role": "TG-family-builder", "source": source, "family_contract": FAMILY_CONTRACT,
                           "prompt": _write(folder / "build-prompt.md", (PACKAGE / "outer_prompts/build_family.md").read_bytes()),
                           "seed_count": 15, "next_branch": branch+"-next", "selection_ref": job["outputs"][stage],
                           "required_output": "task_family_v1 plus exact registered Player identity and 15-seed runtime receipt",
                           "instruction": "Generate ONE family. Keep complete goal, task type, objects/assets and target identities fixed for all seeds; small bounded poses only. Register all seeds with the original Player runtime. Never send Meta, coverage rationale, prior guidance or solutions to pure P. Native build failures stay pending; never substitute another task/seed silently."}
                request["request_id"] = fingerprint(request)
                job.update(phase="build", build_request=_put(folder / "build-request.json", request))
            return self._save(db, job, "tg."+stage+".completed")

    def deliver_family(self, branch, response, baseline_run_root):
        # Seal a delivery intent before creating the next branch. A crash is retried
        # with the exact same immutable input and deterministic child branch ID.
        with self.store.transaction() as db:
            job = self._job(db, branch, active=True)
            if job["phase"] not in {"build", "launch_pending", "launched"}:
                raise ValueError("TG has no selected family to build")
            req = load_ref(job["build_request"])
            if response.get("request_id") != req["request_id"]:
                raise ValueError("family delivery request mismatch")
            family = validate_family(response["family"])
            if family["source_task_id"] != req["source"]["id"] or family["goal"] != req["source"]["original_goal"]:
                raise ValueError("generated family does not preserve selected source/complete goal")
            parent = self.store._state(db, branch)
            ctx = {**parent["template"], **family["task"], "run_root": str(Path(baseline_run_root).resolve())}
            settings = {**parent["campaign"], "dev_seeds": [r["seed"] for r in family["seed_variants"]]}
            if set(settings["dev_seeds"]) & set(settings["unseen_seeds"]):
                raise ValueError("new family dev seeds overlap unchanged unseen seeds")
            if not job.get("build_delivery") and Path(ctx["run_root"]).exists():
                raise ValueError("next family baseline workspace must be new")
            for (raw,) in db.execute("SELECT state FROM branches"):
                state = json.loads(raw)
                if state["branch"] != req["next_branch"] and state.get("source_task_id") == family["source_task_id"]:
                    raise ValueError("selected source was allocated after the TG snapshot")
                for r in state["rounds"]:
                    for old in (r["context"]["run_root"], r.get("guided_run_root")):
                        if old and state["branch"] != req["next_branch"] and (
                                Path(ctx["run_root"]).is_relative_to(Path(old)) or Path(old).is_relative_to(Path(ctx["run_root"]))):
                            raise ValueError("next family requires a new Player workspace")
            payload = {"response": response, "context": ctx}
            if job.get("build_delivery"):
                if load_ref(job["build_delivery"]) != payload:
                    raise ValueError("changed family delivery replay")
                if job["phase"] == "launched":
                    return job
            else:
                job.update(phase="launch_pending", build_delivery=_put(self._folder(branch) / "build-delivery.json", payload))
                self._save(db, job, "tg.family_registered_launch.pending")
        # Initialize a fresh campaign with the same settings, replacing dev seeds
        # only according to the newly registered 15-seed family.
        run_root = Path(ctx["run_root"])
        if not run_root.exists():
            run_root.mkdir(parents=True)
        _put(run_root / "campaign.json", settings)
        _put(run_root / "tasks.json", [family["task"]])
        self.store.start(req["next_branch"], family, ctx, parent["model"], parent["effort"])
        with self.store.transaction() as db:
            job = self._job(db, branch, active=True)
            job.update(phase="launched", next_branch=req["next_branch"])
            return self._save(db, job, "tg.next_family_baseline.requested")
