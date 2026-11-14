"""Existing user-provided Responses endpoint; no new AC/Player model protocol."""
import fcntl
import hashlib
import json
from pathlib import Path
import urllib.error
import urllib.parse
import urllib.request
from .artifacts import seal,read_ref,publish
from .contracts import parse_json,require
from .identity import canonical


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None


class ResponsesDriver:
    def __init__(self,config,audit_root,*,transport=None,cached_only=False):
        self.cached_only=cached_only
        self.config=config;self.root=Path(audit_root).resolve();self.root.mkdir(parents=True,exist_ok=True,mode=0o700)
        self.transport=transport or urllib.request.build_opener(NoRedirect).open

    def call(self,prompt,request_id):
        cfg=self.config;values={}
        for line in Path(cfg['provider_env_file']).read_text().splitlines():
            if line.lstrip().startswith('#'):continue
            key,sep,value=line.partition('=')
            if sep:values[key.strip()]=value.strip().strip(chr(34)).strip(chr(39))
        require(values.get('RATS_ISAAC_API_KEY') and values.get('RATS_ISAAC_BASE_URL'),'provider_not_configured')
        base=values['RATS_ISAAC_BASE_URL'];url=urllib.parse.urlsplit(base)
        require(url.scheme in ('https','http') and url.hostname and not url.username and not url.password and not url.query and not url.fragment,
                'invalid configured provider endpoint')
        key=hashlib.sha256(request_id.encode()).hexdigest();folder=self.root/key;folder.mkdir(exist_ok=True,mode=0o700)
        prompt_hash=hashlib.sha256(prompt.encode()).hexdigest()
        marker=dict(request_id=request_id,prompt_sha256=prompt_hash,model=cfg['model'],reasoning_effort=cfg['reasoning_effort'])
        cached=folder/'result.json'
        if cached.exists():
            result=parse_json(cached.read_bytes());require(result['binding']==marker,'changed API request replay')
            return dict(text=read_ref(result['text'],self.root,json_value=False).decode(),receipt=result['receipt'])
        require(not self.cached_only,'cached_response_unavailable')
        pending=folder/'attempt.json'
        require(not pending.exists(),'provider_request_outcome_unknown; inspect prior attempt before explicit retry')
        publish(pending,canonical(marker).encode())
        payload=dict(model=cfg['model'],store=False,reasoning={'effort':cfg['reasoning_effort']},
                     input=[dict(role='user',content=prompt)])
        if cfg.get('max_output_tokens') is not None:payload['max_output_tokens']=cfg['max_output_tokens']
        seal(folder/'objects',payload)
        request=urllib.request.Request(base.rstrip('/')+'/responses',data=json.dumps(payload).encode(),
            headers={'Authorization':'Bearer '+values['RATS_ISAAC_API_KEY'],'Content-Type':'application/json'})
        try:
            with self.transport(request,timeout=cfg.get('request_timeout_s',180)) as response:raw=parse_json(response.read())
        except urllib.error.HTTPError as error:
            seal(folder/'objects',dict(status='error',http_status=error.code))
            raise RuntimeError('provider_http_'+str(error.code)) from None
        except (OSError,ValueError):raise RuntimeError('provider_transport_or_json_error') from None
        raw_ref=seal(folder/'objects',raw)
        require(raw.get('model')==cfg['model'],'unexpected_response_model')
        require(raw.get('status')=='completed','incomplete_response')
        texts=[part['text'] for item in raw.get('output',[]) if item.get('type')=='message'
               for part in item.get('content',[]) if part.get('type')=='output_text']
        require(texts and all(isinstance(t,str) for t in texts),'empty_response')
        text_ref=seal(folder/'objects','\n'.join(texts),suffix='.txt')
        receipt=seal(folder/'objects',dict(request_id=request_id,response_id=raw.get('id'),model=raw['model'],
            status=raw['status'],usage=raw.get('usage'),raw_response=raw_ref,prompt_sha256=prompt_hash))
        publish(cached,canonical(dict(binding=marker,text=text_ref,receipt=receipt)).encode())
        return dict(text='\n'.join(texts),receipt=receipt)


def execute_request(request_path,*,allow_examples=False,transport=None,cached_only=False):
    from .pipeline import ProposalPipeline
    path=Path(request_path);request=parse_json(path.read_bytes())
    config=read_ref(request['model_config_ref'])
    pipeline=ProposalPipeline.from_request(path,allow_examples=allow_examples)
    validated,payload=pipeline._request(request['request_id'])
    from .corrections import execute_corrected
    driver=ResponsesDriver(config,path.parent/'provider-audit',transport=transport,cached_only=cached_only)
    # Serialize this request across recovery callers without holding the global
    # pipeline/coordinator locks during network calls.
    with (path.parent/(validated['request_id']+'.execution.lock')).open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        return execute_corrected(pipeline,validated,payload,driver)
