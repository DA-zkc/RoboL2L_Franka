"""The ledger counts native calls, not successful API results or tool labels."""
import time
from .storage import read, write


class BudgetStop(BaseException):
    """Not catchable by generated programs' ordinary Exception handlers."""


class Budget:
    def __init__(self, path, limits):
        self.path, self.limits = path, limits
        self.state = read(path) if path.exists() else {
            "episodes": 0, "ticks": 0, "confirmed_ticks": 0, "uncertain_ticks": 0,
            "settle_ticks": 0, "probe_ticks": 0, "probe_episode_ids": [],
            "attempts": 0, "reset_requests": 0, "resets_completed": 0,
            "episode": None, "active": None, "started_at": time.time(),
            "model": {"responses": 0, "input_tokens": 0, "cached_input_tokens": 0,
                      "output_tokens": 0, "reasoning_output_tokens": 0},
        }
        self.save()

    def save(self):
        write(self.path, self.state)

    def model_limit(self):
        m, c = self.state["model"], self.limits
        return any(m.get(k, 0) >= c["max_" + k] for k in
                   ("responses", "input_tokens", "output_tokens"))

    def remaining(self, phase="learning"):
        reserve = phase == "learning"
        return {
            "episodes": self.limits["max_episodes"] - self.state["episodes"] -
                        (self.limits["reserve_episodes"] if reserve else 0),
            "ticks": self.limits["max_control_ticks"] - self.state["ticks"] -
                     (self.limits["reserve_ticks"] if reserve else 0),
            "probe_episodes": self.limits["max_probe_episodes"] - len(self.state["probe_episode_ids"]),
            "probe_ticks": self.limits["max_probe_ticks"] - self.state["probe_ticks"],
        }

    def begin(self, attempt_id, *, billing, phase, max_ticks, new_episode):
        if self.state["active"]:
            raise ValueError("an unfinished attempt requires recovery")
        if billing not in ("normal", "extra_probe") or phase not in ("learning", "validation", "evaluation"):
            raise ValueError("invalid billing class or phase")
        if type(max_ticks) is not int or max_ticks < 0:
            raise ValueError("max_ticks must be a nonnegative integer")
        if phase == "learning" and self.model_limit():
            raise BudgetStop("model_budget")
        self.check_time()
        available = self.remaining(phase)
        if new_episode and available["episodes"] <= 0:
            raise BudgetStop("episode_budget")
        if not new_episode and not self.state["episode"]:
            raise ValueError("there is no live episode; request a reset")
        ep = self.state["episodes"] + 1 if new_episode else self.state["episode"]["id"]
        ep_ticks = 0 if new_episode else self.state["episode"]["ticks"]
        if max_ticks > min(available["ticks"], self.limits["max_ticks_per_episode"] - ep_ticks):
            raise BudgetStop("requested ticks exceed unreserved allowance")
        if billing == "extra_probe":
            if max_ticks > available["probe_ticks"] or available["probe_ticks"] <= 0:
                raise BudgetStop("probe_tick_budget")
            if ep not in self.state["probe_episode_ids"] and available["probe_episodes"] <= 0:
                raise BudgetStop("probe_episode_budget")
        self.state["attempts"] += 1
        self.state["active"] = dict(id=attempt_id, billing=billing, phase=phase,
                                     max_ticks=max_ticks, used=0, pending_tick=False)
        if new_episode:
            self.state["episodes"] += 1
            self.state["reset_requests"] += 1
            self.state["episode"] = {"id": ep, "ticks": 0, "valid": False}
        self.save()

    def check_time(self):
        if time.time() - self.state["started_at"] >= self.limits["max_wall_seconds"]:
            raise BudgetStop("wall_time_budget")

    def before_tick(self, *, settling=False):
        self.check_time()
        a, s = self.state["active"], self.state
        if not a or a["pending_tick"]:
            raise BudgetStop("unsettled native tick")
        if a["used"] >= a["max_ticks"]:
            raise BudgetStop("attempt_tick_limit")
        if self.remaining(a["phase"])["ticks"] <= 0 or s["episode"]["ticks"] >= self.limits["max_ticks_per_episode"]:
            raise BudgetStop("control_tick_budget")
        probe = a["billing"] == "extra_probe"
        if probe:
            if self.remaining()["probe_ticks"] <= 0:
                raise BudgetStop("probe_tick_budget")
            ep = s["episode"]["id"]
            if ep not in s["probe_episode_ids"]:
                if self.remaining()["probe_episodes"] <= 0:
                    raise BudgetStop("probe_episode_budget")
                s["probe_episode_ids"].append(ep)
            s["probe_ticks"] += 1
        s["ticks"] += 1
        s["episode"]["ticks"] += 1
        s["settle_ticks"] += int(settling)
        a["used"] += 1
        a["pending_tick"] = True
        self.save()  # Durable reservation before entering the native simulator.

    def after_tick(self):
        self.state["active"]["pending_tick"] = False
        self.state["confirmed_ticks"] += 1
        self.save()

    def reset_done(self):
        self.state["resets_completed"] += 1
        self.state["episode"]["valid"] = True
        self.save()

    def finish(self):
        a = self.state["active"]
        if a and a["pending_tick"]:
            self.state["uncertain_ticks"] += 1
            self.state["episode"]["valid"] = False
        self.state["active"] = None
        self.save()

    def recover(self):
        active = self.state["active"]
        self.finish()
        if self.state["episode"]:
            self.state["episode"]["valid"] = False
        self.save()
        return active
