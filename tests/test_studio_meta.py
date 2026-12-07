"""Observe both phases at the model boundary, including same-name library replacement."""
import hashlib,io,json,tempfile,unittest,zipfile
from pathlib import Path
from robol2l_deploy.adapters.mock import MockAdapter
from robol2l_deploy.runtime import StationRuntime
from robol2l_deploy.cap.experiment import ExperimentController
from robol2l_deploy.cap.skills import SkillLibrary
from robol2l_deploy.cap.review_input import review_request

class StudioMeta(unittest.TestCase):
    def test_request_boundary_and_evidence_export(self):
        for condition in ('kit',''):
            with self.subTest(condition=condition),tempfile.TemporaryDirectory() as folder:
                root=Path(folder);runtime=StationRuntime(MockAdapter(),root/'rt');
                skills=SkillLibrary(root/'libraries')
                def install(name,marker):
                    data=io.BytesIO()
                    with zipfile.ZipFile(data,'w') as z:z.writestr('tips.md',marker)
                    skills.install(name,data.getvalue())
                install('kit','FIRST_GUIDANCE_678');install('station-default','UNRELATED_882')
                sent={}
                class Model:
                    label='test-receiver'
                    def decide(self,messages):
                        phase=json.loads(messages[-1]['content'][0]['text'])['experiment']['phase'];sent[phase]=messages
                        if phase=='review':return dict(kind='finish',reason='fixture',post='fixture',task_outcome='unknown',outcome_evidence='fixture')
                        return dict(kind='program',reason='fixture',source='result = set_gripper(0.4)',pre_a='fixture',pre_b='fixture')
                ctl=ExperimentController(runtime,Model,root/'exp',skills=skills)
                ctl.start('fixture','fixture observed',True,reference_library=condition);ctl.thread.join(10)
                self.assertEqual(skills.describe()['active'],'station-default')
                install('kit','REPLACEMENT_099')
                ctl.confirm_reset(ctl.state['session_id'],True,'fixture reset',0,return_authorized=True);ctl.thread.join(15)
                self.assertEqual(set(sent),{'generate','review'})
                for phase,msg in sent.items():
                    raw=json.dumps(msg);self.assertEqual(raw.count('FIRST_GUIDANCE_678'),int(bool(condition)))
                    for token in ['UNRELATED_882','REPLACEMENT_099']:self.assertNotIn(token,raw)
                    if phase=='review':
                        delivered,_=review_request(msg,json.loads(msg[-1]['content'][0]['text']))
                        self.assertEqual(json.dumps(delivered).count('FIRST_GUIDANCE_678'),int(bool(condition)))
                ref=ctl.state['reference_material'];self.assertEqual(ref['status'],'present' if condition else 'absent')
                rid=ctl.state['session_id']
                with zipfile.ZipFile(io.BytesIO(ctl.archive(rid))) as z:
                    archived=[z.read(n) for n in z.namelist() if '/model-requests/' in n and n.endswith('.json')]
                    self.assertTrue(archived)
                    if condition:self.assertEqual(hashlib.sha256(z.read(rid+'/meta-reference.json')).hexdigest(),ref['sha256'])
                    else:self.assertNotIn(rid+'/meta-reference.json',z.namelist())
                if condition:
                    (ctl.folder/'meta-reference.json').write_text('{}')
                    with self.assertRaisesRegex(ValueError,'digest_mismatch'):ctl.build_request(runtime.get_observation(),'generate')
                runtime.close()
