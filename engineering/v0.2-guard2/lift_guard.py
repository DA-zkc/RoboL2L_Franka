"""Bowl engineering regression only. Never supplied as an Actor skill.

Evidence is the entire RGB-D target mask in a fixed camera, before any spatial
crop. Unique same-label detections with score >= 0.5 in this single-target scene are the identity
association assumption, not ground truth or a general tracking solution.
"""
import math


def median(values):
    values = sorted(float(x) for x in values)
    n = len(values)
    return (values[(n - 1) // 2] + values[n // 2]) / 2


def lift_guard(before, after):
    report = {"assessment": "unknown", "reason": "missing or invalid evidence"}
    if before is None or after is None:
        return report
    for observation in (before, after):
        if not observation.get("identity_ok") or not observation.get("quality_ok"):
            return report
        if observation.get("filtered", True) or len(observation.get("points", [])) < 100:
            return report
        if not all(math.isfinite(float(v)) for p in observation["points"] for v in p):
            return report
        if not all(math.isfinite(float(v)) for v in observation["hand"]):
            return report
    if (before["scene"] != after["scene"] or before["target"] != after["target"] or
        before["camera"] != after["camera"] or before["frame"] != after["frame"] or
        before["camera_pose"] != after["camera_pose"] or before["timestamp"] >= after["timestamp"]):
        report["reason"] = "identity, frame, fixed camera, time or scene mismatch"
        return report
    z0 = median([p[2] for p in before["points"]])
    z1 = median([p[2] for p in after["points"]])
    object_dz = z1 - z0
    hand_dz = float(after["hand"][2]) - float(before["hand"][2])
    supported = object_dz >= .05 and hand_dz >= .08 and abs(object_dz - hand_dz) <= .03
    return {"assessment": "supported" if supported else "not_supported",
            "reason": "uncropped target displacement and measured hand displacement",
            "object_median_before": z0, "object_median_after": z1,
            "object_dz": object_dz, "hand_dz": hand_dz, "displacement_difference": abs(object_dz - hand_dz),
            "points_before": len(before["points"]), "points_after": len(after["points"]),
            "scene": before["scene"], "camera": before["camera"], "frame": before["frame"]}


def capture_target():
    # No robot action occurs between these public sensor calls.
    observation = get_observation()
    camera = observation.cameras['agentview']
    detections = segment_text('agentview', 'bowl')
    if not detections.ok:
        return None
    candidates = [s for s in detections.segmentations if s.score >= .5]
    if len(candidates) != 1:
        return None
    segmentation = candidates[0]
    cloud = mask_to_point_cloud(segmentation, camera_name='agentview', target_frame='robot_base')
    hand = get_robot_state().end_effector_poses['primary'].position
    ctx = get_task_context()
    return {'points': cloud.points, 'hand': [float(v) for v in hand],
            'target': segmentation.label, 'identity_ok': segmentation.label == 'bowl',
            'quality_ok': segmentation.score > 0 and cloud.frame == 'robot_base', 'filtered': False,
            'scene': ctx.metadata['runner_episode_id'], 'camera': 'agentview', 'frame': cloud.frame,
            'camera_pose': [float(v) for v in camera.camera_pose.position] + [float(v) for v in camera.camera_pose.quaternion_wxyz],
            'timestamp': camera.timestamp_s}
