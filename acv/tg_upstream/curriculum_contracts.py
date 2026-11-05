"""Closed, summary-only curriculum contracts. No trace URI is dereferenced."""
from copy import deepcopy
import json
import math
from typing import Any

JsonObject = dict[str, Any]
OBJECTIVE = "Collect valuable uncovered Strategic and Tactical learning experience through complete LIBERO-90 tasks for a transferable final Meta-library."
META = {"strategic", "tactical", "both"}
RECORDS = {
    "ac_experiences": "id loop_id source_task_id meta_type summary applicability limitations counterexamples unresolved_questions verification_status evidence_refs supersedes_id",
    "feedback_summaries": "id loop_id variant_id decision reason guidance_used learning_effect_summary cost_summary failure_kind evidence_refs",
    "historical_tasks": "id source_task_id loop_id goal category initial_conditions interaction_structure status feedback_refs",
    "trace_refs": "id uri label",
}
LISTS = {"applicability", "limitations", "counterexamples", "unresolved_questions", "evidence_refs", "initial_conditions", "interaction_structure", "feedback_refs"}

class CurriculumError(ValueError):
    def __init__(self, code: str, details: list[str]):
        self.code, self.details = code, details
        super().__init__(code + ": " + "; ".join(details))

def fail(code, detail):
    raise CurriculumError(code, [detail])

def closed(obj, fields, path):
    if not isinstance(obj, dict) or set(obj) != set(fields.split()):
        fail("schema_fields", path)

def string(value, path, nonempty=False):
    if not isinstance(value, str) or (nonempty and not value.strip()):
        fail("schema_type", path)

def strings(value, path):
    if not isinstance(value, list) or any(not isinstance(v, str) for v in value):
        fail("schema_type", path)

def enum(value, choices, path):
    if not isinstance(value, str) or value not in choices:
        fail("schema_enum", path)

def standard(value):
    if value is None or type(value) in (str, bool, int): return
    if type(value) is float and math.isfinite(value): return
    if isinstance(value, list):
        for v in value: standard(v)
        return
    if isinstance(value, dict) and all(isinstance(k, str) for k in value):
        for v in value.values(): standard(v)
        return
    fail("invalid_json", "Only finite standard JSON values are allowed")

def text_size(value):
    if isinstance(value, str): return len(value)
    if isinstance(value, list): return sum(text_size(v) for v in value)
    if isinstance(value, dict): return sum(text_size(v) for v in value.values())
    return 0

def validate_bundle(data: JsonObject) -> JsonObject:
    return _validate_bundle(data, 12000, 6000)

def validate_bundle_configured(data: JsonObject, config: JsonObject) -> JsonObject:
    limits = [config.get("ac_summary_max_chars", 12000), config.get("feedback_summary_max_chars", 6000)]
    if any(type(v) is not int or v < 1 for v in limits): fail("config_limit", "Positive character limits required")
    return _validate_bundle(data, *limits)

def _validate_bundle(data, ac_limit, feedback_limit):
    standard(data)
    closed(data, "schema_version bundle_id created_at research_contract ac_experiences feedback_summaries historical_tasks trace_refs", "bundle")
    if data["schema_version"] != "curriculum_v1": fail("schema_version", "bundle")
    for k in ("bundle_id", "created_at"): string(data[k], k, True)
    contract = data["research_contract"]
    closed(contract, "objective candidate_limit token_budget max_active_loops", "research_contract")
    if contract["objective"] != OBJECTIVE: fail("research_objective", "objective must preserve the fixed research objective")
    if type(contract["candidate_limit"]) is not int or contract["candidate_limit"] < 1: fail("candidate_limit", "positive integer required")
    if contract["token_budget"] is not None or type(contract["max_active_loops"]) is not int or contract["max_active_loops"] != 3: fail("research_limits", "token_budget must be null and max_active_loops 3")
    registry = {}
    for kind, fields in RECORDS.items():
        if not isinstance(data[kind], list): fail("schema_type", kind)
        for row in data[kind]:
            closed(row, fields, kind)
            for k, v in row.items():
                if k in LISTS: strings(v, kind + "." + k)
                elif k == "supersedes_id":
                    if v is not None: string(v, k, True)
                elif k == "guidance_used":
                    if v is not None and type(v) is not bool: fail("schema_type", k)
                else: string(v, kind + "." + k, k in {"id", "summary", "loop_id", "source_task_id", "variant_id"})
            if row["id"] in registry: fail("duplicate_id", row["id"])
            registry[row["id"]] = (kind, row)
            if kind == "ac_experiences":
                enum(row["meta_type"], META, "meta_type")
                enum(row["verification_status"], {"accepted", "refused", "unverified", "mixed"}, "verification_status")
                if text_size(row) > ac_limit: fail("summary_too_long", row["id"])
            if kind == "feedback_summaries":
                enum(row["decision"], {"ACCEPT", "REFUSED", "ADJUST", "UNKNOWN"}, "decision")
                enum(row["failure_kind"], {"learning", "infrastructure", "unknown", "none"}, "failure_kind")
                if text_size(row) > feedback_limit: fail("feedback_too_long", row["id"])
            if kind == "historical_tasks": enum(row["status"], {"practiced", "accepted", "refused"}, "status")
    children = {}
    for kind, row in registry.values():
        for key in ("evidence_refs", "feedback_refs"):
            for ref in row.get(key, []):
                if ref not in registry: fail("missing_reference", ref)
                if key == "feedback_refs" and registry[ref][0] != "feedback_summaries": fail("reference_kind", ref)
        parent = row.get("supersedes_id")
        if parent is not None:
            if parent not in registry or registry[parent][0] != "ac_experiences": fail("invalid_supersession", row["id"])
            old = registry[parent][1]
            if (old["loop_id"], old["meta_type"]) != (row["loop_id"], row["meta_type"]): fail("invalid_supersession", row["id"])
            if parent in children: fail("supersession_fork", parent)
            children[parent] = row["id"]
    for start in children:
        seen = set(); node = start
        while node in children:
            if node in seen: fail("supersession_cycle", start)
            seen.add(node); node = children[node]
    return deepcopy(data)

def validate_bundle_update(previous: JsonObject | None, incoming: JsonObject, config: JsonObject | None = None) -> JsonObject:
    config = {} if config is None else config
    incoming = validate_bundle_configured(incoming, config)
    if previous is None: return incoming
    previous = validate_bundle_configured(previous, config)
    if previous["bundle_id"] == incoming["bundle_id"] and previous != incoming: fail("bundle_record_mutated", "bundle_id")
    for kind in RECORDS:
        new = {r["id"]: r for r in incoming[kind]}
        for old in previous[kind]:
            if old["id"] not in new: fail("bundle_history_missing", old["id"])
            if new[old["id"]] != old: fail("bundle_record_mutated", old["id"])
    return incoming


def validate_stage_output(stage: str, result: JsonObject, snapshot: JsonObject, upstream: dict[str, JsonObject]) -> JsonObject:
    standard(result)
    if not isinstance(result, dict):
        fail("schema_type", "Stage output must be an object")
    refs = set(snapshot["registry"])
    def references(value):
        strings(value, "references")
        for ref in value:
            if ref not in refs: fail("missing_reference", ref)
    def row(obj, fields, lists=(), enums=None):
        closed(obj, fields, stage)
        for k, v in obj.items():
            if k in lists: strings(v, k)
            elif k == "overlap_with_active_loops":
                if not isinstance(v, dict): fail("schema_type", k)
            else: string(v, k)
        for k, choices in (enums or {}).items(): enum(obj[k], choices, k)
        if "supporting_refs" in obj: references(obj["supporting_refs"])
    def array(obj, key):
        if not isinstance(obj[key], list): fail("schema_type", key)
        return obj[key]
    def unique(values, name):
        if len(values) != len(set(values)): fail("duplicate_" + name, name)
    def cold():
        if result["status"] == "cold_start" and not snapshot["cold_start"]: fail("cold_start_inconsistent", stage)
        if snapshot["cold_start"] and result["status"] != "cold_start": fail("cold_start_inconsistent", stage)
    explanation_key = "limitations" if stage == "propose" else "missing_information"
    if result.get("status") == "insufficient_information" and (not isinstance(result.get(explanation_key), list) or not any(isinstance(v,str) and v.strip() for v in result[explanation_key])):
        fail("missing_information", stage)
    if stage == "coverage":
        closed(result, "status coverage learning_questions missing_information", stage)
        enum(result["status"], {"analysis", "cold_start", "insufficient_information"}, "status")
        closed(result["coverage"], "strategic tactical", "coverage")
        for kind in ("strategic", "tactical"):
            for item in array(result["coverage"], kind): row(item, "finding supporting_refs", {"supporting_refs"})
        issues = []
        for item in array(result, "learning_questions"):
            row(item, "issue_id meta_type learning_question evidence_status supporting_refs counterevidence_or_alternatives potential_experience_value relevant_task_conditions overlap_with_active_loops uncertainty", {"supporting_refs", "counterevidence_or_alternatives", "relevant_task_conditions"}, {"meta_type":META,"evidence_status":{"unresolved_issue","scope_boundary","conflicting_experience","unexplored_condition","insufficient_information"}})
            string(item["issue_id"], "issue_id", True)
            row(item["overlap_with_active_loops"], "summary supporting_refs", {"supporting_refs"})
            issues.append(item["issue_id"])
        unique(issues, "issue")
        if set(issues) & refs: fail("duplicate_id", "issue collides with input record")
        strings(result["missing_information"], "missing_information")
        cold()
        if result["status"] == "cold_start" and (issues or any(result["coverage"].values())): fail("status_payload", stage)
    elif stage == "propose":
        closed(result, "status candidates limitations", stage)
        enum(result["status"], {"proposed","cold_start","insufficient_information","no_grounded_candidates"}, "status")
        strings(result["limitations"], "limitations")
        coverage = upstream.get("coverage", upstream.get("coverage_analysis"))
        if coverage is None: fail("missing_upstream", "coverage")
        validate_stage_output("coverage", coverage, snapshot, {})
        issues = {q["issue_id"] for q in coverage["learning_questions"]}
        refs.update(issues)
        catalog = {r["id"]:r for r in snapshot["task_space"]}
        ids=[]; sources=[]
        for item in array(result,"candidates"):
            row(item,"candidate_id source_task_id task_goal linked_issue_ids meta_type learning_opportunity potential_experience_value required_conditions difference_from_prior_and_active_work supporting_refs uncertainty",{"linked_issue_ids","required_conditions","supporting_refs"},{"meta_type":META})
            string(item["candidate_id"], "candidate_id", True)
            source = item["source_task_id"]
            if source not in catalog: fail("unknown_source",source)
            if source in snapshot["excluded_sources"]: fail("ineligible_source",source)
            if item["task_goal"] != catalog[source]["original_goal"]: fail("goal_mismatch",source)
            if not item["linked_issue_ids"] or not set(item["linked_issue_ids"]) <= issues: fail("unknown_issue",item["candidate_id"])
            if item["candidate_id"] in refs: fail("duplicate_id", item["candidate_id"])
            ids.append(item["candidate_id"]);sources.append(source)
        unique(ids,"candidate");unique(sources,"source")
        if len(ids)>snapshot["research_contract"]["candidate_limit"]: fail("candidate_limit",stage)
        cold()
        if (result["status"] == "proposed") != bool(ids): fail("status_payload",stage)
    elif stage == "select":
        closed(result,"status selected candidate_reviews set_rationale unfilled_reason missing_information",stage)
        enum(result["status"],{"selected","no_selection","cold_start","insufficient_information"},"status")
        for key in ("set_rationale","unfilled_reason"):string(result[key],key)
        strings(result["missing_information"],"missing_information")
        proposal = upstream.get("propose",upstream.get("task_candidates"))
        if proposal is None: fail("missing_upstream","propose")
        validate_stage_output("propose",proposal,snapshot,upstream)
        candidates={c["candidate_id"]:c for c in proposal["candidates"]}
        coverage = upstream.get("coverage", upstream.get("coverage_analysis"))
        refs.update(q["issue_id"] for q in coverage["learning_questions"])
        refs.update(candidates)
        selected=[]; sources=[];reviews={}
        for item in array(result,"selected"):
            row(item,"candidate_id source_task_id linked_issue_ids why_now supporting_refs uncertainty",{"linked_issue_ids","supporting_refs"})
            candidate=candidates.get(item["candidate_id"])
            if candidate is None: fail("unknown_candidate",item["candidate_id"])
            if item["source_task_id"] != candidate["source_task_id"] or item["linked_issue_ids"] != candidate["linked_issue_ids"]:fail("candidate_mismatch",item["candidate_id"])
            selected.append(item["candidate_id"]);sources.append(item["source_task_id"])
        unique(selected,"candidate");unique(sources,"source")
        for item in array(result,"candidate_reviews"):
            row(item,"candidate_id disposition reason supporting_refs",{"supporting_refs"},{"disposition":{"selected","deferred","ineligible","unsupported"}})
            if item["candidate_id"] not in candidates or item["candidate_id"] in reviews:fail("candidate_review",item["candidate_id"])
            reviews[item["candidate_id"]]=item["disposition"]
        cold()
        if (result["status"]=="selected") != bool(selected):fail("status_payload",stage)
        if result["status"] in {"selected","no_selection"} and set(reviews)!=set(candidates):fail("candidate_reviews_incomplete",stage)
        if {k for k,v in reviews.items() if v=="selected"} != set(selected):fail("candidate_review_mismatch",stage)
        if result["status"]=="cold_start" and reviews:fail("status_payload",stage)
        limit=snapshot["research_contract"]["selection_limit"]
        if len(selected)>limit:fail("selection_limit",stage)
        if result["status"] in {"selected","no_selection"} and len(selected)<limit and not result["unfilled_reason"].strip():fail("unfilled_reason",stage)
    else:fail("unknown_stage",stage)
    return deepcopy(result)
