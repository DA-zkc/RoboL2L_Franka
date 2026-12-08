import json
from pathlib import Path
import tempfile
import unittest
from studio_preview.evidence import evidence


class ArchivedEvidence(unittest.TestCase):
    def test_read_scope_and_identity(self):
        with tempfile.TemporaryDirectory() as base:
            root=Path(base);run=root/'run-a';run.mkdir()
            (run/'experiment.json').write_text(json.dumps({'session_id':'run-a','initial':{'images':[{'file':'before-0.jpg'}]}}))
            (run/'before-0.jpg').write_bytes(b'frozen')
            folder=run/'model-requests';folder.mkdir();rid='a'*32
            path=folder/(rid+'.json')
            path.write_text(json.dumps(dict(request_id=rid,phase='generate',messages=[{'role':'user','content':'Recorded text'}],secret='not public')))
            self.assertEqual(evidence(root,'run-a','requests')[0][0]['request_id'],rid)
            data,_=evidence(root,'run-a','request',rid)
            self.assertEqual(data['messages'][0]['content'],'Recorded text')
            self.assertNotIn('secret',data)
            self.assertEqual(evidence(root,'run-a','initial-image','before-0.jpg')[0],b'frozen')
            for session,kind,name in [('run-b','request',rid),('../run-a','request',rid),('run-a','initial-image','missing.jpg'),('run-a','request','../file')]:
                with self.assertRaises(ValueError):evidence(root,session,kind,name)
            path.write_text(json.dumps(dict(request_id='b'*32)))
            with self.assertRaises(ValueError):evidence(root,'run-a','request',rid)
