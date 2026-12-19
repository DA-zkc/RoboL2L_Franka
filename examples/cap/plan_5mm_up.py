# Read-only planning. Do not execute the returned trajectory.
state = get_robot_state()
pose = state.end_effector_poses["primary"]
goal = Pose(pose.position + [0., 0., 0.005], pose.quaternion_wxyz, pose.frame)
plan = plan_motion(goal, arm="primary")
result = {"planned": plan.ok, "frame": pose.frame, "diagnostics": plan.diagnostics}
