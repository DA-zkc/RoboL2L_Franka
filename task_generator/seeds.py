"""Outcome-independent candidate IDs and uniform development seed retention."""

class NeedMoreSeeds(ValueError):
    """Continue the same task's sampler; this is not a task-generation failure."""


class NeedsGeneratorRevision(ValueError):
    """A constant task-entity distribution cannot supply fifteen initial states."""


def select_fifteen(passed, rng):
    if any(type(seed) is not int or seed < 0 for seed in passed):
        raise ValueError('seed IDs must be nonnegative integers')
    if len(passed) != len(set(passed)):
        raise ValueError('duplicate seed candidates')
    if len(passed) < 15:
        raise NeedMoreSeeds('fewer than fifteen environment-qualified candidates')
    return sorted(rng.sample(sorted(passed), 15))


def next_candidates(cursor, count=20, excluded=frozenset()):
    if type(cursor) is not int or cursor < 0 or type(count) is not int or count < 1:
        raise ValueError('positive candidate count and nonnegative cursor required')
    result = []
    while len(result) < count:
        if cursor not in excluded:
            result.append(cursor)
        cursor += 1
    return result, cursor
