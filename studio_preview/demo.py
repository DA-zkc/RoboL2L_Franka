"""Public, deterministic interface examples. No Runtime, camera, driver or credentials."""
import json
import time

RUN='demo-001'
PROGRAM={'program_id':'c001','source':'state = get_robot_state()\nresult = state','source_file':'v00/c001/source.py','status':'finished','feedback':{'calls':[{'id':'demo-call','tool':'get_robot_state','line':1,'ok':True,'output':{'synthetic':True,'arm':'primary'}}],'ok':True}}
RECORD=dict(session_id=RUN,goal='Inspect the software workcell',criteria='A robot-state receipt is recorded.',status='completed',attempts=0,synthetic=True,physical_task_success=False,outcome='completion_unverified',reference_material={'status':'absent','source':'frozen_run','condition':'without','names':[]},versions=[dict(version='v00',status='finished',programs=[PROGRAM],outcome='completion_unverified',post='Software fixture only.')])
def read(path):
    endpoint=path.partition('?')[0]
    data={'state':dict(job_generation=1,hand_busy=False,capabilities=dict(embodiment="franka_fr3",arms=["primary"],synthetic=True,motion_enabled=False,busy=False,paused=False,faulted=False,cameras=['global','wrist'],robot_backend='mock'),connection=dict(status='state_read',checked_at_s=time.time(),robot_state={'synthetic':True})),
          'experiment/state':dict(status='idle',attempts=0,busy=False,initial_position_config=dict(configured=True,required=False,reference={'sha256':'demo-pose','gripper_positions':{'primary':0.8}})),
          'experiment/settings':dict(mode='fixture',profiles={}), 'experiment/presets':dict(presets=[dict(name='Inspect workcell',goal=RECORD['goal'],criteria=RECORD['criteria'],speed=.05)]),
          'agent-activity':{}, 'experiment/skills':dict(active=None,libraries=[dict(name='Example reference',file_count=1)]),
          'experiment/records':dict(records=[RECORD])}
    if endpoint in ('experiment/requests','experiment/request'):
        from urllib.parse import parse_qs,urlsplit
        query=parse_qs(urlsplit(path).query)
        if query.get('id')!=[RUN]:raise ValueError()
        rid='a'*32
        row=dict(request_id=rid,phase='generate',status='finished',version='v00',program_id='c001')
        if endpoint=='experiment/request' and query.get('file')!=[rid]:raise ValueError()
        value=[row] if endpoint=='experiment/requests' else dict(row,messages=[dict(role='user',content='Public fixture prompt')])
        return json.dumps(value).encode(),'application/json','fixture'
    if endpoint=='stream':
        wrist='camera=wrist' in path; depth='depth=1' in path
        bg='#223c42' if depth else '#435b55'
        svg=f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 460"><defs><pattern id="g" width="40" height="40" patternUnits="userSpaceOnUse"><path d="M40 0H0V40" fill="none" stroke="#c6dfd2" opacity=".16"/></pattern></defs><rect width="640" height="460" fill="{bg}"/><rect width="640" height="460" fill="url(#g)"/><g fill="none" stroke="#c7e8cb" stroke-width="3"><rect x="{245 if wrist else 190}" y="130" width="170" height="140" rx="12"/><circle cx="402" cy="255" r="46"/></g><text x="25" y="427" fill="white" font-family="sans-serif" font-size="18">{'WRIST' if wrist else 'GLOBAL'} / {'DEPTH' if depth else 'COLOR'} / SOFTWARE FIXTURE</text></svg>"""
        return svg.encode(),'image/svg+xml','fixture'
    if endpoint in ('experiment/record','experiment/export'):
        if path.split('id=')[-1]!=RUN:raise ValueError()
        if endpoint.endswith('export'):
            import io,zipfile
            out=io.BytesIO()
            with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
                z.writestr(RUN+'/experiment.json',json.dumps(RECORD))
                key='a'*32
                z.writestr(RUN+'/model-requests/'+key+'.json',json.dumps({'request_id':key,'phase':'generate','messages':[{'role':'user','content':'Public fixture prompt'}]}))
            return out.getvalue(),'application/zip','fixture'
        value=RECORD
    else:value=data[endpoint]
    return json.dumps(value).encode(),'application/json','fixture'
