"""Read actual native host identity and usage, without copying private reasoning."""
import json
from pathlib import Path
from .storage import write


def inspect_session(path, expected_path=None):
    contexts, responses, metadata = [], {}, None
    with Path(path).open() as f:
        for line in f:
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                continue  # The host may be appending the final line.
            p = item.get("payload", {})
            if item.get("type") == "session_meta":
                metadata = {k: p.get(k) for k in ("id", "originator", "cli_version", "model_provider", "source")}
            elif item.get("type") == "turn_context":
                contexts.append({"model": p.get("model"), "effort": p.get("effort")})
            elif item.get("type") == "token_usage_record" and p.get("response_id"):
                responses[p["response_id"]] = p["usage"]
    actual_path = ((metadata or {}).get("source") or {}).get("subagent", {}).get("thread_spawn", {}).get("agent_path")
    if expected_path and actual_path != expected_path:
        raise ValueError("host receipt does not match the dispatched agent")
    if not contexts or any(c != {"model": "gpt-6-astra", "effort": "high"} for c in contexts):
        raise ValueError("actual host model/effort is not gpt-6-astra/high")
    usage = {key: sum(r.get(key, 0) for r in responses.values()) for key in
             ("input_tokens", "cached_input_tokens", "output_tokens", "reasoning_output_tokens")}
    usage["responses"] = len(responses)
    return {"metadata": metadata, "contexts": contexts, "agent_path": actual_path, "usage": usage}


def find_session(agent_path):
    root = Path("/home/solution/.codex/sessions")
    for path in sorted(root.rglob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True):
        with path.open() as f:
            first = f.readline()
        if agent_path in first:
            return path
    raise ValueError("native host session not found yet")


def refresh(root):
    from .storage import read
    receipt_path = Path(root) / "host.json"
    if not receipt_path.exists():
        raise ValueError("bind the actual fresh host Actor before physical execution")
    receipt = read(receipt_path)
    actual = inspect_session(receipt["session_file"], receipt["agent_path"])
    write(Path(root) / "usage.json", actual)
    return actual
