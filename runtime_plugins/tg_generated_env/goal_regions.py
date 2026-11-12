"""Public task-region markers in ordinary RGB, separate from private oracle data."""
import math
import re
import xml.etree.ElementTree as ET
from task_proposer.contracts import require

COLORS={'blue':[.05,.25,1.,1.],'red':[1.,.05,.05,1.],'green':[.05,.8,.15,1.],'yellow':[1.,.85,.05,1.],'purple':[.7,.1,.9,1.],'cyan':[.05,.9,.9,1.]}


def validate_public_goal_region(condition_id,profile,instruction):
    region=profile.get('public_region');require(isinstance(region,dict) and region.get('schema_version')=='public_goal_region_v1','workspace goal needs public region binding')
    require(re.fullmatch('[a-zA-Z0-9_:-]+',condition_id),'unsafe public goal condition ID')
    require(region.get('label') and region['label'].lower() in instruction.lower(),'public instruction must identify visible goal region')
    require(region.get('color') in COLORS and region['color'] in region['label'].lower(),'public region label/color mismatch')
    require(region.get('source_region_name') and region.get('source_refs'),'public region source provenance missing')
    lower=profile['region_xy_lower_m'];upper=profile['region_xy_upper_m'];source_lower=region['source_xy_lower_m'];source_upper=region['source_xy_upper_m'];translation=region['translation_m']
    values=[*lower,*upper,*source_lower,*source_upper,*translation,region['support_height_m']]
    require(len(lower)==len(upper)==len(source_lower)==len(source_upper)==2 and len(translation)==3 and all(type(v) in (float,int) and math.isfinite(v) for v in values),'finite public source region dimensions required')
    require(all(a<b for a,b in zip(lower,upper)),'empty public goal region')
    require(all(math.isclose(lower[i],source_lower[i]+translation[i],abs_tol=1e-10) and math.isclose(upper[i],source_upper[i]+translation[i],abs_tol=1e-10) for i in range(2)),'public marker differs from source-derived goal bounds')
    return dict(condition_id=condition_id,label=region['label'],color=region['color'],lower_m=list(lower),upper_m=list(upper),support_height_m=region['support_height_m'],source_refs=region['source_refs'],source_region_name=region['source_region_name'],source_artifact=region.get('source_artifact'),source_xy_lower_m=source_lower,source_xy_upper_m=source_upper)


def install_public_goal_regions(worldbody,regions):
    """Four opaque visual border strips; zero collision masks and zero mass."""
    for region in regions:
        if region.get('source_artifact'):
            from task_proposer.artifacts import read_ref
            from task_generator.source_scene import parse_source_scene
            scene=parse_source_scene(read_ref(region['source_artifact'],json_value=False).decode(),region['source_refs'][0])
            rows={r['target']+'_'+r['name']:r for r in scene['regions']}
            source=rows[region['source_region_name']]
            require(source['ranges']==[region['source_xy_lower_m']+region['source_xy_upper_m']],'visible region differs from actual source BDDL bytes')
        lo=region['lower_m'];hi=region['upper_m'];center=[(a+b)/2 for a,b in zip(lo,hi)];half=[(b-a)/2 for a,b in zip(lo,hi)]
        border=min(.002,min(half)/8);height=.0002
        for index,(pos,size) in enumerate([([lo[0],center[1]],[border,half[1]]),([hi[0],center[1]],[border,half[1]]),([center[0],lo[1]],[half[0],border]),([center[0],hi[1]],[half[0],border])]):
            ET.SubElement(worldbody,'geom',name='tg_public_goal_'+region['condition_id']+'_'+str(index),type='box',pos=' '.join(map(str,[*pos,region['support_height_m']+2*height])),size=' '.join(map(str,[*size,height])),rgba=' '.join(map(str,COLORS[region['color']])),contype='0',conaffinity='0',mass='0',group='1')
