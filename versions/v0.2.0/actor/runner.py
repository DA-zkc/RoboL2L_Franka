"""Task-local learning protocol; no planner, critic or automatic policy search."""
import copy
import difflib
import json
from pathlib import Path
import time
from .budget import Budget, BudgetStop
from .storage import Journal, digest, encoded, identifier, immutable, inside, read, write


class Runner:
    def __init__(self, root, backend_factory=None):
        self.root = Path(root).resolve()
        self.config = read(self.root / "config.json")
        self.workspace = self.root / "workspace"
        self.journal = Journal(self.root / "events.jsonl")
        self.budget = Budget(self.root / "budget.json", self.config["budget"])
        self.state = read(self.root / "state.json")
        self.backend_factory = backend_factory
        self.backend = None
        self.verify()
        # A committed learning transaction may precede its materialized state file.
        for line in self.journal.path.read_text().splitlines():
            event = json.loads(line)
            if event["kind"] == "learning_update" and event.get("revision", 0) > self.state.get("learning_revision", 0):
                self.state["learning"] = event["state"]
                self.state["learning_revision"] = event["revision"]
                self.state["pending_feedback"] = None
        if self.budget.state["active"]:
            active = self.budget.recover()
            self.state["pending_feedback"] = active["id"]
            self.state["scene_epoch"] += 1
            self.invalidate()
            receipt = {"id": active["id"], "status": "interrupted", "program_ok": False,
                       "task_success": None, "needs_reset": True, "cost": copy.deepcopy(self.budget.state),
                       "note": "No replay. Pending native tick is an uncertain upper bound."}
            self.receipt(active["id"], receipt)
            self.link_knowledge(receipt)
            self.journal.add("recovered", receipt=receipt)
            self.save()
        elif self.budget.state["episode"]:
            # Python process recovery cannot resurrect a simulator scene.
            if self.budget.state["episode"]["valid"]:
                self.state["scene_epoch"] += 1
                self.invalidate()
            self.budget.state["episode"]["valid"] = False
            self.budget.save()
            self.save()
        reviewed = {json.loads(line)["feedback"]["attempt_id"] for line in self.journal.path.read_text().splitlines()
                    if json.loads(line).get("feedback")}
        if self.state["status"] in ("learning", "environment_blocked"):
            for path in (self.root / "attempts").glob("*/receipt.json"):
                receipt = read(path)
                if receipt.get("phase", "learning") == "learning" and receipt["id"] not in reviewed:
                    self.state["pending_feedback"] = receipt["id"]
                    self.link_knowledge(receipt)
        self.save()

    def verify(self):
        manifest = read(self.root / "manifest.json")
        if digest(encoded(self.config)) != manifest["config_sha256"]:
            raise ValueError("frozen configuration changed")
        for name, expected in manifest["inputs"].items():
            if digest((self.workspace / name).read_bytes()) != expected:
                raise ValueError("frozen Actor input changed: " + name)
        for name, expected in manifest["source_hashes"].items():
            if digest(Path(name).read_bytes()) != expected:
                raise ValueError("frozen runtime source changed: " + name)
        for name, expected in manifest.get("snapshots", {}).items():
            if digest(inside(self.root, name).read_bytes()) != expected:
                raise ValueError("runtime snapshot changed: " + name)
        for path in list((self.root / "attempts").glob("*/receipt.json")) + list((self.root / "analyses").glob("*/receipt.json")):
            receipt = read(path)
            public = self.workspace / "receipts" / f"{receipt['id']}.json"
            if read(public) != receipt:
                raise ValueError("public receipt changed")
            if "evidence_manifest_sha256" not in receipt:
                continue
            directory = self.workspace / "evidence" / receipt["id"]
            if digest((directory / "manifest.json").read_bytes()) != receipt["evidence_manifest_sha256"]:
                raise ValueError("public evidence manifest changed")
            for name, expected in read(directory / "manifest.json")["files"].items():
                if digest(inside(directory, name).read_bytes()) != expected:
                    raise ValueError("public evidence changed")

    def save(self):
        write(self.root / "state.json", self.state)
        write(self.workspace / "status.json", self.status())
        learning = self.state["learning"]
        write(self.workspace / "learning_state.json", learning)
        lines = ["# Task learning state", "", "## Tentative learning plan", "", learning.get("plan", "Not yet proposed."),
                 "", "## Knowledge and experience", ""]
        for item in learning.get("knowledge", []):
            lines += [f"- {item['id']} [{item['kind']}; {item['assessment']}; {item['validity']}; review={bool(item.get('pending_review'))}]: {item['claim']}",
                      f"  Applicability: {item.get('conditions', 'unspecified')}",
                      f"  Evidence: {', '.join(item.get('evidence_refs', []))}"]
        lines += ["", "## Next decision", "", learning.get("next", "")]
        (self.workspace / "learning_state.md").write_text("\n".join(lines) + "\n")

    def status(self):
        return {"status": self.state["status"], "scene_epoch": self.state["scene_epoch"],
                "pending_feedback": self.state["pending_feedback"], "pending_knowledge_reviews": self.pending_reviews(), "budget": copy.deepcopy(self.budget.state),
                "learning_remaining": self.budget.remaining(), "submission": self.state.get("submission")}

    def receipt(self, attempt_id, receipt):
        immutable(self.root / "attempts" / attempt_id / "receipt.json", receipt)
        immutable(self.workspace / "receipts" / f"{attempt_id}.json", receipt)

    def evidence_refs(self, refs):
        if not isinstance(refs, list):
            raise ValueError("evidence_refs must be a list")
        for ref in refs:
            p = inside(self.workspace, ref)
            if not p.is_file() or p.relative_to(self.workspace).parts[0] not in ("evidence", "receipts", "input"):
                raise ValueError("evidence reference must name an available input, receipt or public evidence file")

    def invalidate(self):
        for item in self.state["learning"].get("knowledge", []):
            if item["scope"] in ("scene", "conditional"):
                item["validity"] = "needs_revalidation"

    def pending_reviews(self):
        return {x["id"]: x["pending_review"] for x in self.state["learning"].get("knowledge", []) if x.get("pending_review")}

    def link_knowledge(self, receipt):
        path = self.root / "attempts" / receipt["id"] / "request.json"
        refs = read(path).get("knowledge_refs", []) if path.exists() else []
        for item in self.state["learning"].get("knowledge", []):
            if item["id"] not in refs:
                continue
            history = item.setdefault("trials", [])
            if not any(x["attempt_id"] == receipt["id"] for x in history):
                result = receipt.get("result")
                history.append({"attempt_id": receipt["id"], "status": receipt["status"],
                    "program_ok": receipt.get("program_ok"), "result": result,
                    "scene_epoch": receipt.get("scene_epoch"), "receipt": f"receipts/{receipt['id']}.json"})
            item["pending_review"] = receipt["id"]

    def learn(self, request):
        if self.state["status"] not in ("learning", "environment_blocked"):
            raise ValueError("learning is closed; final reflections belong in findings.md")
        pending = self.state["pending_feedback"]
        if pending and request.get("after") != pending:
            raise ValueError("feedback must identify the actual pending receipt")
        refs = request.get("evidence_refs", [])
        self.evidence_refs(refs)
        if pending and (not request.get("observed") or not request.get("next")):
            raise ValueError("feedback requires actual observations and a next decision")
        # Validate a detached candidate. Rejected requests cannot change K or the journal.
        learning = copy.deepcopy(self.state["learning"])
        if "plan" in request:
            if not isinstance(request["plan"], str) or not request["plan"].strip():
                raise ValueError("learning plan must be nonempty")
            learning["plan"] = request["plan"]
        entries = {x["id"]: x for x in learning.get("knowledge", [])}
        seen = set()
        for value in request.get("knowledge", []):
            item = copy.deepcopy(value)
            key = identifier(item["id"])
            if key in seen:
                raise ValueError("duplicate knowledge update")
            seen.add(key)
            if item["kind"] not in ("observation", "estimate", "hypothesis", "unknown"):
                raise ValueError("invalid knowledge kind")
            if item["scope"] not in ("scene", "conditional", "task") or not item.get("claim"):
                raise ValueError("knowledge requires a claim and a valid scope")
            if item["scope"] == "conditional" and not item.get("conditions"):
                raise ValueError("conditional knowledge requires applicability conditions")
            if item.get("assessment") not in ("untested", "inconclusive", "supported", "contradicted", "superseded") or not item.get("reason"):
                raise ValueError("knowledge requires an explicit assessment and reason")
            evidence = item.get("evidence_refs", [])
            self.evidence_refs(evidence)
            if item["assessment"] != "untested" and not evidence:
                raise ValueError("assessed knowledge needs actual evidence")
            prior = entries.get(key, {})
            trial = prior.get("pending_review")
            if trial and (item["assessment"] == "untested" or f"receipts/{trial}.json" not in evidence):
                raise ValueError("review linked attempt with its receipt and a non-untested assessment")
            for reserved in ("trials", "assessment_history", "pending_review"):
                if reserved in item:
                    raise ValueError("Runner-owned knowledge field: " + reserved)
            history = copy.deepcopy(prior.get("assessment_history", []))
            history.append({"assessment": item["assessment"], "reason": item["reason"], "evidence_refs": evidence,
                            "after": pending, "scene_epoch": self.state["scene_epoch"]})
            item.update(scene_epoch=self.state["scene_epoch"], validity="actor_assessed", origin="current_task",
                        trials=prior.get("trials", []), assessment_history=history, pending_review=None)
            entries[key] = item
        if any(item.get("pending_review") for item in entries.values()):
            raise ValueError("feedback must review every knowledge entry linked to the pending attempt")
        learning["knowledge"] = list(entries.values())
        learning["next"] = request.get("next", learning.get("next", ""))
        revision = self.state.get("learning_revision", 0) + 1
        # One durable commit contains the complete validated update and actual feedback.
        feedback = None if not pending else {"attempt_id": pending,
            "receipt_sha256": digest((self.workspace / "receipts" / f"{pending}.json").read_bytes()),
            "observed": request["observed"], "next": request["next"], "evidence_refs": refs,
            "program_change": request.get("program_change"), "plan_change": request.get("plan")}
        encoded(learning)  # Reject nonfinite/nonserializable values before any write.
        self.journal.add("learning_update", state=learning, revision=revision, feedback=feedback)
        self.state.update(learning=learning, learning_revision=revision, pending_feedback=None)
        self.save()
        return self.status()

    def bundle(self, request, attempt_id):
        source_path = inside(self.workspace, request["program"])
        paths = [inside(self.workspace, name) for name in request.get("helpers", [])] + [source_path]
        if len(paths) > 16 or any(p.suffix != ".py" or not p.is_file() for p in paths):
            raise ValueError("program and helper files must be existing Python files")
        dependencies = {}
        knowledge = {}
        for name in request.get("knowledge_files", []):
            p = inside(self.workspace, name)
            if p.suffix != ".json":
                raise ValueError("knowledge dependencies must be JSON")
            knowledge[name] = read(p)
            dependencies[name] = digest(p.read_bytes())
        source = "task_knowledge = " + repr(knowledge) + "\n"
        for p in paths:
            data = p.read_bytes()
            dependencies[str(p.relative_to(self.workspace))] = digest(data)
            source += f"\n# source: {p.relative_to(self.workspace)}\n" + data.decode() + "\n"
        if len(source.encode()) > 1024 * 1024:
            raise ValueError("program bundle exceeds 1 MiB")
        directory = self.root / "programs" / attempt_id
        directory.mkdir(parents=True, exist_ok=True)
        target = directory / "program.py"
        if target.exists() and target.read_text() != source:
            raise ValueError("immutable program version changed")
        target.write_text(source)
        data = {"sha256": digest(source.encode()), "dependencies": dependencies,
                "program": str(target), "source_program": request["program"]}
        immutable(directory / "manifest.json", data)
        previous = self.state.get("last_program")
        if previous:
            prior = Path(previous).read_text()
            (directory / "change.diff").write_text("".join(difflib.unified_diff(prior.splitlines(True), source.splitlines(True),
                                                                         fromfile="previous", tofile=attempt_id)))
        self.state["last_program"] = str(target)
        return data

    def attempt(self, request, *, phase="learning", bundle_override=None):
        from .evidence import Evidence
        attempt_id = identifier(request["id"])
        request_path = self.root / "attempts" / attempt_id / "request.json"
        if request_path.exists():
            if read(request_path) != request:
                raise ValueError("request ID reused with different content")
            receipt_path = request_path.with_name("receipt.json")
            if receipt_path.exists():
                return read(receipt_path)
            raise ValueError("unfinished request; recover before continuing, never replay")
        if phase == "learning":
            if self.state["status"] != "learning" or self.state["pending_feedback"]:
                raise ValueError("learning is closed or the previous result still needs feedback")
            if self.pending_reviews():
                raise ValueError("linked knowledge still needs review")
            if not self.state["learning"].get("plan"):
                raise ValueError("propose a tentative learning plan before the first physical attempt")
        knowledge_refs = request.get("knowledge_refs", [])
        active_ids = {x["id"] for x in self.state["learning"].get("knowledge", []) if x.get("assessment") != "superseded"}
        if not isinstance(knowledge_refs, list) or any(not isinstance(x, str) for x in knowledge_refs) or len(set(knowledge_refs)) != len(knowledge_refs) or not set(knowledge_refs) <= active_ids:
            raise ValueError("knowledge_refs must uniquely reference existing active knowledge")
        if (self.root / "analyses" / attempt_id).exists():
            raise ValueError("ID already belongs to an analysis")
        if request.get("label") not in ("execute", "probe", "mixed"):
            raise ValueError("label must be execute, probe or mixed")
        if not request.get("purpose"):
            raise ValueError("an attempt needs a concise purpose")
        if request.get("billing") == "extra_probe" and (not request.get("question") or not request.get("decision_relevance")):
            raise ValueError("extra probes need a question and how the result affects the next decision")
        seed = request.get("seed", self.state.get("seed"))
        allowed = self.config["task"]["dev_seeds"] if phase != "evaluation" else self.config["task"].get("eval_seeds", [])
        if type(seed) is not int or seed not in allowed:
            raise ValueError("seed is outside the current protocol")
        mode = request.get("start", "continue")
        if mode not in ("reset", "continue"):
            raise ValueError("start must be reset or continue")
        new_episode = mode == "reset"
        ep = self.budget.state["episode"]
        if not new_episode and (self.backend is None or not ep or not ep["valid"] or seed != self.state.get("seed")):
            raise ValueError("continuation has no known live state; reset explicitly")
        bundle = bundle_override or (self.bundle(request, attempt_id) if request["op"] == "run" else None)
        self.budget.begin(attempt_id, billing=request["billing"], phase=phase,
                          max_ticks=request["max_ticks"], new_episode=new_episode)
        immutable(request_path, request)
        self.journal.add("attempt_before", request=request, phase=phase, program=bundle,
                         scene_epoch=self.state["scene_epoch"], budget=copy.deepcopy(self.budget.state))
        self.state["seed"] = seed
        if new_episode:
            self.state["scene_epoch"] += 1
            self.invalidate()
        self.save()
        directory = self.workspace / "evidence" / attempt_id
        evidence = Evidence(directory, lambda: {"attempt_id": attempt_id, "episode_id": self.budget.state["episode"]["id"],
            "scene_epoch": self.state["scene_epoch"], "episode_ticks": self.budget.state["episode"]["ticks"], "timestamp": time.time()})
        outcome = {"program_ok": False, "task_success": None}
        status, error = "completed", None
        recording = False
        try:
            if self.backend is None:
                if self.backend_factory:
                    self.backend = self.backend_factory(self.config, self.budget)
                else:
                    from .aspire import Aspire
                    self.backend = Aspire(self.config, self.budget)
            self.backend.start_recording(self.root / "raw" / attempt_id, seed)
            recording = True
            if new_episode:
                evidence.save("reset-observation", self.backend.reset(seed))
            if request["op"] == "run":
                outcome = self.backend.execute(bundle["program"], evidence, self.root / "scratch" / attempt_id)
                codes = [str(c.get("error_code", "")).lower() for c in outcome.get("calls", [])]
                if any("provider_unavailable" in c or "adapter_failed" in c for c in codes):
                    status = "environment_blocked"
                outcome["task_success"] = self.backend.success()
            else:
                outcome = {"program_ok": True, "task_success": None, "result": {"status": "observation_only"}}
            evidence.save("final-observation", self.backend.observe())
        except BudgetStop as exc:
            status, error = "budget_limited", str(exc)
        except (TimeoutError, ConnectionError) as exc:
            status, error = "environment_blocked", f"{type(exc).__name__}: {exc}"
        except Exception as exc:
            status, error = "environment_blocked", f"{type(exc).__name__}: {exc}"
        finally:
            if recording:
                try:
                    self.backend.finalize(outcome, status)
                except Exception as exc:
                    status, error = "environment_blocked", f"recording failed: {type(exc).__name__}: {exc}"
            self.budget.finish()
        if error:
            outcome["error"] = error
        public_outcome = evidence.value(outcome)
        evidence_hash = evidence.seal()
        receipt = {"id": attempt_id, "status": status, **public_outcome, "phase": phase,
            "billing": request["billing"], "label": request["label"], "start": mode, "seed": seed,
            "scene_epoch": self.state["scene_epoch"], "program": bundle,
            "evidence_dir": str(directory), "evidence_manifest_sha256": evidence_hash,
            "cost": copy.deepcopy(self.budget.state), "remaining": self.budget.remaining(phase)}
        self.receipt(attempt_id, receipt)
        self.journal.add("attempt_after", receipt=receipt)
        if phase == "learning":
            self.state["pending_feedback"] = attempt_id
            self.link_knowledge(receipt)
        if status == "environment_blocked":
            self.state["status"] = "environment_blocked"
            self.budget.state["episode"]["valid"] = False
            self.budget.save()
        self.save()
        return receipt

    def submit(self, request):
        if self.state["status"] != "learning" or self.state["pending_feedback"]:
            raise ValueError("finish pending feedback before submitting")
        if not request.get("reason"):
            raise ValueError("submission needs an evidence-based selection reason")
        self.evidence_refs(request.get("evidence_refs", []))
        active = {x["id"] for x in self.state["learning"].get("knowledge", []) if x["assessment"] != "superseded"}
        review = request.get("knowledge_review", [])
        if self.pending_reviews() or not isinstance(review, list) or len(review) != len(set(review)) or set(review) != active:
            raise ValueError("knowledge_review must list every active knowledge ID after checking its current assessment and applicability")
        bundle = self.bundle(request, "submission")
        submission = {"knowledge_review": review, "learning_revision": self.state.get("learning_revision", 0), "program": bundle, "reason": request["reason"], "evidence_refs": request.get("evidence_refs", []),
                      "validation_seeds": self.config["task"]["dev_seeds"], "selected_at": time.time()}
        immutable(self.root / "submission.json", submission)
        self.state.update(status="submitted", submission=submission)
        self.journal.add("submitted", submission=submission)
        self.save()
        return submission

    def validate(self):
        if (self.root / "validation.json").exists():
            return read(self.root / "validation.json")
        if self.state["status"] != "submitted":
            raise ValueError("select and lock a submission first")
        bundle = read(self.root / "submission.json")["program"]
        if digest(Path(bundle["program"]).read_bytes()) != bundle["sha256"]:
            raise ValueError("submitted code changed")
        receipts = []
        for seed in self.config["task"]["dev_seeds"]:
            request = dict(id=f"validation_{seed}", op="run", start="reset", seed=seed, billing="normal", label="execute",
                           purpose="Final development validation of the already locked submission.",
                           max_ticks=self.config["budget"]["max_ticks_per_episode"])
            try:
                receipt = self.attempt(request, phase="validation", bundle_override=bundle)
            except BudgetStop as exc:
                receipt = {"status": "budget_limited", "error": str(exc), "seed": seed, "task_success": None}
            receipts.append(receipt)
            if receipt["status"] == "environment_blocked":
                break
        passed = len(receipts) == len(self.config["task"]["dev_seeds"]) and all(
            x.get("program_ok") and x.get("task_success") and x["status"] == "completed" for x in receipts)
        result = {"passed": passed, "scope": "development only; not held-out or generalization", "receipts": receipts,
                  "program_sha256": bundle["sha256"], "cost": copy.deepcopy(self.budget.state)}
        immutable(self.root / "validation.json", result)
        immutable(self.workspace / "validation.json", result)
        self.state["status"] = "task_achieved" if passed else (
            "environment_blocked" if any(x["status"] == "environment_blocked" for x in receipts) else "development_failed")
        self.journal.add("frozen", result=result)
        self.save()
        return result

    def analyze(self, request):
        from .sandbox import analyze
        from .evidence import Evidence
        self.budget.check_time()
        key = identifier(request["id"])
        directory = self.root / "analyses" / key
        if (self.root / "attempts" / key).exists():
            raise ValueError("ID already belongs to a physical attempt")
        if (directory / "request.json").exists():
            if read(directory / "request.json") != request:
                raise ValueError("analysis ID reused with different request")
            if (directory / "receipt.json").exists():
                return read(directory / "receipt.json")
            raise ValueError("analysis interrupted; preserve its snapshot and use a new ID")
        target = inside(self.workspace, request["script"])
        source = target.read_bytes()
        refs = request.get("evidence_refs", [])
        self.evidence_refs(refs)
        outputs = [inside(self.workspace, p) for p in request.get("outputs", [])]
        evidence = Evidence(self.workspace / "evidence" / key, lambda: {"analysis_id": key, "scene_epoch": self.state["scene_epoch"]})
        snapshot = evidence.directory / "script.py"
        snapshot.write_bytes(source)
        evidence.files["script.py"] = digest(source)
        immutable(directory / "request.json", request)
        self.journal.add("analysis_before", id=key, script=request["script"], sha256=digest(source), evidence_refs=refs)
        try:
            result = analyze(self.workspace, str(snapshot.relative_to(self.workspace)))
        except Exception as exc:
            result = {"returncode": None, "error": f"{type(exc).__name__}: {exc}"}
        for index, output in enumerate(outputs):
            if output.is_file():
                name = f"output-{index}{output.suffix}"
                data = output.read_bytes()
                (evidence.directory / name).write_bytes(data)
                evidence.files[name] = digest(data)
        receipt = {"id": key, "kind": "analysis", "status": "completed" if result.get("returncode") == 0 else "failed",
            "script_sha256": digest(source), "script_snapshot": str(snapshot.relative_to(self.workspace)),
            "evidence_refs": refs, "result": result, "scene_epoch": self.state["scene_epoch"],
            "evidence_dir": str(evidence.directory), "evidence_manifest_sha256": evidence.seal()}
        immutable(directory / "receipt.json", receipt)
        immutable(self.workspace / "receipts" / f"{key}.json", receipt)
        self.journal.add("analysis_after", receipt=receipt)
        return receipt

    def handle(self, request):
        self.verify()
        op = request.get("op")
        if op in ("run", "observe", "reset"):
            if str(request.get("id", "")).startswith("validation_"):
                raise ValueError("reserved request identity")
            if op == "reset" and request.get("start") != "reset":
                raise ValueError("reset requires start=reset")
            return self.attempt(request)
        if op == "learn":
            return self.learn(request)
        if op == "submit":
            return self.submit(request)
        if op == "validate":
            return self.validate()
        if op == "status":
            return self.status()
        if op == "analyze":
            return self.analyze(request)
        if op == "finish":
            if self.state["status"] not in ("learning", "environment_blocked"):
                raise ValueError("cannot overwrite a locked submission or terminal result")
            status = request.get("status")
            if status not in ("budget_exhausted", "insufficient_information", "insufficient_capability", "safety_stop", "environment_blocked"):
                raise ValueError("invalid stop reason; task success is determined by validation")
            if not request.get("reason"):
                raise ValueError("a stop needs a reason")
            self.state.update(status=status, stop_reason=request["reason"])
            self.journal.add("stopped", status=status, reason=request["reason"])
            self.save()
            return self.status()
        raise ValueError("unknown operation")
