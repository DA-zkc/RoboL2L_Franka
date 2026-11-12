"""Fair finite mechanism access search; candidate geometry is never changed."""
from collections import deque


def _geometry_round_robin(candidates):
    groups={}
    for candidate in candidates:
        groups.setdefault(candidate.get('source_geom'),deque()).append(candidate)
    active=deque(groups.values())
    while active:
        group=active.popleft()
        yield group.popleft()
        if group:active.append(group)


def interleave_mechanism_candidates(contact_candidates,grasp_candidates):
    """Rotate original centers, supplements, refined, external and tilted external contacts.

    Each category also rotates source geometries, so one detailed collision
    mesh cannot hide every other part. Preserve every occurrence, its metadata,
    and order within each geometry/category. This is used only for mechanism
    access; free-object grasp search keeps its independently validated order.
    """
    categories=[[],[],[],[],[]]
    for candidate in grasp_candidates:
        categories[1 if 'native_geometry_sampling' in candidate else 0].append(candidate)
    for candidate in contact_candidates:
        categories[4 if 'external_orientation_refinement_rad' in candidate else 2 if 'orientation_refinement_rad' in candidate else 3].append(candidate)
    active=deque(_geometry_round_robin(group) for group in categories if group)
    result=[]
    while active:
        group=active.popleft()
        try:result.append(next(group))
        except StopIteration:continue
        active.append(group)
    return result
