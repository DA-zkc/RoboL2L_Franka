"""Use the Player and the single-cycle AC staging API."""
from pathlib import Path

from player import context, skill_library
from player.journal import Ledger, assemble

from . import campaign
from .storage import read, seal, sha256_file, canonical, digest
from .verifier import metrics


class PlayerAdapter:
    def ac_prompt(self, cycle):
        """Read this cycle's frozen prompt, not the installation's latest default."""
        data, _ = campaign.contract(cycle)
        return {"id": data["prompt"], "path": str(Path(cycle) / "coach/prompt.md"),
                "sha256": data["prompt_sha256"]}

    def reuse_baseline(self, original, cycle):
        """Fork only the AC staging contract, never launch or restage baseline P."""
        original, cycle = Path(original), Path(cycle)
        campaign.contract(original)
        campaign.index(original, verify_only=True)
        from .storage import seal_bytes
        for name in ("protocol.json", "baseline-handoff.json", "history.json", "coach/prompt.md"):
            seal_bytes(cycle / name, (original / name).read_bytes())
        campaign.contract(cycle)

    def prepare(self, cycle, ctx_data, model, effort, campaign_settings=None):
        ctx_data = dict(ctx_data)
        run_root = Path(ctx_data["run_root"]).resolve()
        if campaign_settings is not None:
            if run_root.exists():
                # Retry is legal only after this cycle already froze this campaign.
                if not (Path(cycle) / "protocol.json").exists():
                    raise ValueError("new baseline campaign must not already exist")
            else:
                run_root.mkdir(parents=True)
                seal(run_root / "campaign.json", campaign_settings)
                seal(run_root / "tasks.json", [{k: ctx_data[k] for k in ("benchmark", "suite", "task_id")}])
        ctx = context.build(**ctx_data)
        handoff = campaign.freeze(cycle, ctx, model, effort)
        return {"handoff": handoff, "context": campaign.describe(ctx),
                "settings": context.read_campaign(ctx.run_root), "task": ctx.meta}

    def baseline(self, cycle):
        _, ctx = campaign.contract(cycle)
        history = campaign.index(cycle)
        value = metrics(list(assemble(Ledger(ctx.task_dir, ctx.meta).read()).values()), ctx.dev_seeds)
        return {"history": history, "metrics": value}

    def stage(self, cycle, candidate_path, run_root):
        cycle, run_root = Path(cycle), Path(run_root).resolve()
        if (cycle / "handoff.json").exists():
            handoff = read(cycle / "handoff.json")
            lineage = read(cycle / "lineage.json")
            if Path(handoff["player"]["run_root"]).resolve() != run_root or lineage["candidate_sha256"] != digest(canonical(read(candidate_path))):
                raise ValueError("changed guided handoff retry")
            campaign.report(cycle)
            return handoff
        return campaign.stage(cycle, candidate_path, run_root)

    def guided(self, cycle):
        cycle = Path(cycle)
        data, baseline = campaign.contract(cycle)
        campaign.report(cycle)
        handoff, lineage = read(cycle / "handoff.json"), read(cycle / "lineage.json")
        ctx = context.build(**handoff["player"])
        if ctx.meta != baseline.meta or ctx.aspire_root != baseline.aspire_root:
            raise ValueError("guided Player task/runtime differs from baseline")
        if handoff["model_contract"] != data["model_contract"]:
            raise ValueError("guided model contract differs")
        if skill_library.fingerprint(ctx) != data["skill_library_sha256"]:
            raise ValueError("guided prior skills differ from the frozen baseline")
        if digest(canonical(read(cycle / "coach/candidate.json"))) != lineage["candidate_sha256"]:
            raise ValueError("candidate changed after guided handoff")
        if sha256_file(cycle / "guidance.md") != lineage["guidance_sha256"]:
            raise ValueError("guidance changed")
        history = campaign.collect_history(ctx, policy=data.get("history_policy", campaign.LEGACY))
        value = metrics(list(assemble(Ledger(ctx.task_dir, ctx.meta).read()).values()), ctx.dev_seeds)
        return {"history": history, "metrics": value}

    def validate_candidate(self, candidate):
        campaign.require_dispatchable_candidate(candidate)
