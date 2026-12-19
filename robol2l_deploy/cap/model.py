"""Existing model transport plus a deliberately labelled feedback-driven fixture."""
import base64
import json
import re
from urllib.parse import urlparse
import cv2
from robol2l_deploy.cap.program import compact

SYSTEM = '''You are the RoboL2L deployment Player's basic Code-as-Policy agent.
Write explanations, checkpoint messages and failure explanations in Chinese.
Return exactly one JSON object: {"kind":"program","source":"...","reason":"..."},
{"kind":"finish","reason":"..."}, or {"kind":"assist","reason":"..."}.
Programs call injected public functions directly (no run(api)) and assign a top-level
result. Return values are typed Python objects: use declared attributes such as
plan.ok and plan.trajectory. Nested diagnostics, metadata, error.details and named-arm
collections are mappings: use plan.diagnostics.get("speed_factor"),
plan.diagnostics.get("duration_s"), state.joint_positions["primary"], etc.
Never use dot access for mapping keys. Missing diagnostic keys mean unknown.
The JSON in history is a serialized view, not the live Python return type.
Follow api.return_contract for result fields and examples; do not invent fields.
print records checkpoints. Only import
math is allowed. Pose quaternions are wxyz; metres/radians; single arm is primary.
Use get_task_context() for the assigned task. Use the declared installed subset;
unsupported backends/providers cannot be substituted. Prefer plan_motion with
strategy=None, then check plan.ok before execute_trajectory(plan.trajectory).
For physical station plans you may adjust speed per plan with
MotionStrategy(ik_solver="station", pose_planner="station", time_dilation_factor=s).
Use 0.05 as the starting recommendation, lower for contact/placement/held objects,
and choose within the native coefficient domain 0<s<=1. There is no additional
project speed cap. Explain speed
choices in your Chinese program reason or print. Check the accepted speed_factor
and duration_s in planning feedback.
You receive actual camera RGB images as image inputs, plus robot state and API feedback.
RGB-D arrays, intrinsics and camera poses are available to your program through
get_observation. Decide whether to call segmentation, localization, point-cloud
geometry or grasp generation. These are tools, not mandatory stages.
station plan_motion performs IK and native trajectory generation without an obstacle
model or collision prediction. collision_checked=False means not checked, not clear.
On stale_plan take fresh state and replan. Do not replay old commands after a pause or dispatch.
Inspect collision_coverage. Inter-arm sample checks do not cover obstacles or held objects.
No scene, target registration or software held-object consistency is required to
move or operate the gripper. Native is_grasped/width and images are feedback for
your decisions; grasp generation does not authorize or register a required target.
Check every returned ok/error; use current state and evidence after a failure.
Recoverable perception, grasp-candidate, IK and stale-plan
errors are feedback for YOU to revise: re-observe, choose another grasp/goal/path,
and generate a corrected program. A rejected command is not a controller fault.
Do not request human assistance merely because an API returned recoverable=True.
An unsuccessful grasp with a known native receipt can also be revised from fresh
observations. Use IK/planning feedback to choose reachable goals. Stop on an actual controller
fault, lost communication/unknown execution outcome, or a human pause. 'No automatic
recovery' means no controller reset/Home after such a fault; it does not forbid
task-level perception, planning or code repair. Ask for assistance when a real
external intervention is needed, explaining what remains unresolved.
On explicit continuation, keep the previous conversation and execution evidence,
but read fresh observations. Old program variables, handles and plans are not live;
re-perceive and replan as needed instead of replaying a previous program.
Use functions, if, loops and plain print; no files/network/shell or mutation of public data. ASPIRE executes Python in an
isolated worker. There is no fixed motion distance, rotation, API-call or revision quota.
Do not alter calibration or authorization. Measured endpoint deviation is feedback,
not a controller fault: when execution completed, continue from the measured pose.
IK and path diagnostics report residuals without a project accuracy cutoff; solver
convergence alone does not prove the requested pose was reached. Use the residuals.
When verification.required is false, judge completion from observations yourself;
finish records your judgment, not an independent physical-task verification.
Each response sees fresh observations and prior version feedback. Repair errors
using the line, call trace and error code. A successful program is not task success:
only finish when public observations support completion. Request assist for unavailable
capabilities or inconclusive evidence. All mock results are synthetic.
'''


def messages(api,observation,history,verification):
    content=[{'type':'text','text':json.dumps(dict(task=compact(api.task_context),
        api=api.describe(),observation=compact(observation),
        observation_id=next(reversed(api.runtime.observations),None),
        history=history))}]
    for name,camera in observation.cameras.items():
        ok,encoded=cv2.imencode('.jpg',cv2.cvtColor(camera.rgb,cv2.COLOR_RGB2BGR))
        if ok:
            content.append({'type':'text','text':f'Camera {name}'})
            content.append({'type':'image_url','image_url':{'url':'data:image/jpeg;base64,'+base64.b64encode(encoded).decode()}})
    return [{'role':'system','content':SYSTEM},{'role':'user','content':content}]


class ConfiguredModel:
    label='configured_model'
    @property
    def settings(self): return self.agent.settings
    def decide_cancellable(self, messages, cancel): return self.agent.decide_cancellable(messages, cancel)
    def __init__(self,config):
        names=('base_url','model','reasoning','api_key_env')
        self.config={k:config[k] for k in names}
        if not isinstance(self.config['base_url'],str):raise ValueError('invalid_model_endpoint')
        self.config['base_url']=self.config['base_url'].strip()
        if not self.config['base_url']:raise ValueError('model_endpoint_missing')
        try:url=urlparse(self.config['base_url']);url.port
        except ValueError:raise ValueError('invalid_model_endpoint') from None
        if url.scheme not in ('http','https') or not url.hostname or url.username or url.password or url.query or url.fragment:
            raise ValueError('invalid_model_endpoint')
        if self.config['api_key_env']=='OPENAI_API_KEY' and (url.scheme!='https' or url.hostname!='api.openai.com' or url.port not in (None,443) or url.path.rstrip('/')!='/v1'):
            raise ValueError('OPENAI_API_KEY may only be used with the official OpenAI endpoint')
        if not self.config['model']:raise ValueError('model_name_missing')
        if self.config['reasoning'] not in ('none','low','medium','high','xhigh'):
            raise ValueError('invalid_model_configuration')
        if not re.fullmatch('[A-Za-z_][A-Za-z0-9_]*',self.config['api_key_env']):raise ValueError('invalid_key_environment_name')
        self._agent = None

    @property
    def agent(self):
        from robol2l_deploy.cap.official_agent import OfficialCodingAgent
        if self._agent is None:
            self._agent = OfficialCodingAgent(dict(provider='openai',reasoning=self.config['reasoning'],profiles={'openai':self.config}))
        return self._agent

    def decide(self,messages):return self.agent.decide(messages)


class FeedbackFixture:
    """Integration test model. No LLM call and no claim of model intelligence."""
    label='feedback_fixture_not_llm'
    def decide(self,messages):
        context=json.loads(messages[-1]['content'][0]['text'])
        history=[entry for entry in context['history'] if 'feedback' in entry]
        if not history:
            return {'kind':'program','reason':'Exercise correction of legacy dictionary access.',
                    'source':'state = get_robot_state()\npose = state["end_effector_poses"]["primary"]\nresult = pose'}
        if history and history[-1].get('feedback',{}).get('ok'):
            return {'kind':'finish','reason':'Independent mock state check passed.'}
        error=history[-1].get('feedback',{}).get('error',{}) or {}
        if error.get('type')!='TypeError':return {'kind':'assist','reason':'Unexpected fixture feedback; inspect the evidence.'}
        return {'kind':'program','reason':'Use public object attributes, then plan and check every result.',
                'source':'''import math
state = get_robot_state()
pose = state.end_effector_poses["primary"]
task = get_task_context()
target = Pose(task.metadata["target_position_m"], pose.quaternion_wxyz, state.base_frame)
plan = plan_motion(target)
print("CHECKPOINT planning", plan.ok)
if not plan.ok:
    raise ValueError(plan.error.message)
motion = execute_trajectory(plan.trajectory)
print("CHECKPOINT motion", motion.ok)
if not motion.ok:
    raise ValueError(motion.error.message)
gripper = set_gripper(task.metadata["gripper_position"])
if not gripper.ok:
    raise ValueError(gripper.error.message)
result = {"motion_ok": motion.ok, "gripper_ok": gripper.ok}
'''}
