ENGINEERING_LIFT_ONLY=False
import math
def move_checked(p,q,steps=160):
    r=move_to_pose(Pose(p,q,'robot_base'),max_steps=steps)
    print('motion',p,r.ok,r.steps_executed,r.error)
    return r

def main():
    get_observation()
    bowl=localize_object('bowl',camera_name='agentview',target_frame='robot_base')
    plate=localize_object('plate',camera_name='agentview',target_frame='robot_base')
    if not bowl.ok or not plate.ok:
        return {'stage':'initial_localization_failed'}
    bp=bowl.geometry.pose.position
    high=max(float(row[2]) for row in bowl.point_cloud.points)
    grasp=[float(bp[0])-.040,float(bp[1]),high-.012]
    q=[0,0.7071067811865476,-0.7071067811865476,0]
    opened=open_gripper()
    print('open',opened.ok,opened.error)
    above=[grasp[0],grasp[1],grasp[2]+.18]
    r=move_checked(above,[0,1,0,0])
    if not r.ok:
        return {'stage':'approach_failed'}
    for angle in [-math.pi/6,-math.pi/3,-math.pi/2]:
        qi=[0,math.cos(angle/2),math.sin(angle/2),0]
        r=move_checked(above,qi)
        if not r.ok:
            return {'stage':'orient_failed','angle':angle}
    r=move_checked(grasp,q)
    if r.terminated or r.truncated:
        return {'stage':'descent_ended'}
    actual=get_robot_state().end_effector_poses['primary'].position
    err=sum((float(actual[i])-grasp[i])**2 for i in range(3))**.5
    if err>.005 and err<.02:
        ik=solve_ik(Pose(grasp,q,'robot_base'))
        if not ik.ok:
            return {'stage':'refine_ik_failed'}
        for k in range(30):
            sr=step(RobotAction({'primary':ArmCommand(mode='joint_position',target=ik.joint_positions,gripper_position=1.0,embodiment='libero')}))
            if not sr.ok or sr.terminated or sr.truncated:
                return {'stage':'refine_ended'}
            actual=get_robot_state().end_effector_poses['primary'].position
            err=sum((float(actual[i])-grasp[i])**2 for i in range(3))**.5
            if err<=.005:
                break
    print('grasp_error',err)
    if err>.008:
        return {'stage':'grasp_pose_mismatch'}
    before_lift=capture_target()
    closed=close_gripper()
    print('close',closed.ok,closed.steps_executed,closed.error)
    r=move_checked([grasp[0],grasp[1],.26],q)
    get_observation()
    if not r.ok:
        return {'stage':'lift_failed'}
    after_lift=capture_target()
    guard=lift_guard(before_lift,after_lift)
    print('independent_lift_guard',guard)
    if guard['assessment'] != 'supported':
        return {'stage':'lift_guard_stopped','guard':guard}
    if ENGINEERING_LIFT_ONLY:
        return {'stage':'engineering_lift_only','guard':guard}
    bowl=localize_object('bowl',camera_name='agentview',target_frame='robot_base')
    plate=localize_object('plate',camera_name='agentview',target_frame='robot_base')
    if not bowl.ok or not plate.ok:
        return {'stage':'lift_localization_failed','guard':guard}
    eef=get_robot_state().end_effector_poses['primary'].position
    cloud=crop_point_cloud(bowl.point_cloud,[float(eef[0])-.12,float(eef[1])-.12,float(eef[2])-.11],[float(eef[0])+.12,float(eef[1])+.12,float(eef[2])+.06])
    geom=estimate_geometry(cloud)
    bp=geom.pose.position
    pp=plate.geometry.pose.position
    bottom=min(float(row[2]) for row in cloud.points)
    top=max(float(row[2]) for row in plate.point_cloud.points)
    print('lift_geometry',bp,bottom,'count',geom.point_count,'plate',pp,top)
    if geom.point_count<100:
        return {'stage':'placement_geometry_insufficient','guard':guard}
    target=[float(pp[0])+float(eef[0])-float(bp[0]),float(pp[1])+float(eef[1])-float(bp[1]),.26]
    r=move_checked(target,q)
    if not r.ok:
        return {'stage':'transport_failed'}
    target[2]=top+float(eef[2])-bottom+.015
    r=move_checked(target,q)
    if not r.ok:
        return {'stage':'placement_descent_failed'}
    released=open_gripper()
    print('release',released.ok,released.steps_executed,released.error)
    if released.terminated or released.truncated:
        get_observation()
        return {'stage':'release_ended','guard':guard}
    target[2]+=.15
    r=move_checked(target,q)
    get_observation()
    return {'stage':'placed','guard':guard}
result=main()
