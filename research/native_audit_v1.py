"""Audit only native tool calls, returned modality metadata, model context and usage.
Private reasoning is neither inspected nor copied.
"""
from pathlib import Path
import json
import sys
from actor.storage import read, immutable
from actor.host import inspect_session

root=Path(sys.argv[1]).resolve(); host=read(root/'host.json')
actual=inspect_session(host['session_file'],host['agent_path'])
counts={'custom_tool_calls':0,'image_view_calls':0,'actual_image_content_blocks':0,'host_messages':0}
mentions=[]
for line in Path(host['session_file']).read_text().splitlines():
    row=json.loads(line)
    if row.get('type')!='response_item':continue
    p=row['payload'];kind=p.get('type')
    if kind=='custom_tool_call':
        counts['custom_tool_calls']+=1
        code=p.get('input','')
        counts['image_view_calls']+=code.count('view_image(')
        for banned in ['/home/solution/ASPIRE','/home/solution/AgenticRSI','/home/solution/.codex','smoke-20261101-actor-v1','engineering/v0.2','guard-v0.2']:
            if banned in code:mentions.append({'call_id':p.get('call_id'),'path_mention':banned})
    elif kind=='custom_tool_call_output':
        output=p.get('output',[])
        if isinstance(output,list):
            counts['actual_image_content_blocks']+=sum(x.get('type') in ('input_image','image') for x in output if isinstance(x,dict))
    elif kind=='function_call' and p.get('name')=='send_message':counts['host_messages']+=1
immutable(root/'native-audit-v1.json',{'actual_model_contexts':actual['contexts'],'metadata':actual['metadata'],
    'usage':actual['usage'],'counts':counts,'excluded_path_mentions':mentions,
    'scope':'Tool/modalities audit only; not proof of whole-host OS isolation. No private reasoning inspected or copied.'})
print(json.dumps({'counts':counts,'excluded_path_mentions':mentions,'usage':actual['usage']}))
