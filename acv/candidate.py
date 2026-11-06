"""Validate Coach evidence separately from readiness to guide a new Player."""

UNSUPPORTED_SKILLS = {
    "strategic": "NO_SUPPORTED_STRATEGIC_SKILL",
    "tactical": "NO_SUPPORTED_TACTICAL_SKILL",
}


def validate_candidate(value):
    """Accept a complete pair or an explicitly unsupported, non-dispatchable pair."""
    required = {"guidance", "reconstruction", "diagnosis", "audit", "predictions"}
    if not isinstance(value, dict) or not required <= value.keys():
        raise ValueError("candidate requires guidance, reconstruction, diagnosis, audit and predictions")
    guidance = value["guidance"]
    if not isinstance(guidance, dict) or set(guidance) != set(UNSUPPORTED_SKILLS) or any(
            not isinstance(text, str) or not text.strip() for text in guidance.values()):
        raise ValueError("guidance must contain exactly two nonempty strategic/tactical strings")
    for slot, text in guidance.items():
        if any(marker in text for marker in UNSUPPORTED_SKILLS.values()) and text.strip() != UNSUPPORTED_SKILLS[slot]:
            raise ValueError("an unsupported skill must use its exact marker in the corresponding guidance slot")
    if any(not value[key] for key in ("reconstruction", "diagnosis", "audit")):
        raise ValueError("candidate evidence and audit must be nonempty")
    supported = sum(text.strip() != UNSUPPORTED_SKILLS[slot] for slot, text in guidance.items())
    predictions = value["predictions"]
    if not isinstance(predictions, list) or len(predictions) != supported or any(
            not isinstance(prediction, dict) or any(not prediction.get(key) for key in ("trigger", "behavior", "evidence"))
            for prediction in predictions):
        raise ValueError("one trigger/behavior/evidence prediction is required per supported skill")


def require_dispatchable_candidate(value):
    """An unsupported skill is an honest finding, never guidance for a Player."""
    validate_candidate(value)
    missing = [slot for slot, marker in UNSUPPORTED_SKILLS.items() if value["guidance"][slot].strip() == marker]
    if missing:
        raise ValueError("AC candidate is not ready for Player dispatch: unsupported " + ", ".join(missing) + " skill")
