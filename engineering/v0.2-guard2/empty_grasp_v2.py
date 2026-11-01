def main():
    bowl=localize_object('bowl',camera_name='agentview',target_frame='robot_base')
    if not bowl.ok:
        return {'stage':'initial_localization_failed'}
    bp=bowl.geometry.pose.position
    high=max(float(row[2]) for row in bowl.point_cloud.points)
    p=[float(bp[0])-.04,float(bp[1]),high+.08]
    q=[0,1,0,0]
    open_gripper()
    moved=move_to_pose(Pose(p,q,'robot_base'),max_steps=160)
    if not moved.ok:
        return {'stage':'empty_grasp_approach_failed'}
    before=capture_target()
    close_gripper()
    p[2]+=.13
    moved=move_to_pose(Pose(p,q,'robot_base'),max_steps=160)
    after=capture_target()
    guard=lift_guard(before,after)
    print('empty_grasp_guard',guard)
    return {'stage':'empty_grasp_check','guard':guard,'hand_motion_ok':moved.ok}
result=main()
