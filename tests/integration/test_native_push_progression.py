"""Replay a recorded native missed push with the unchanged original controller."""
import json
import os
from pathlib import Path
import unittest


@unittest.skipUnless(os.environ.get('NATIVE_PUSH_SOURCE_RESULT'),'requires actual recorded native push result')
class RecordedPushProgression(unittest.TestCase):
    def test_bounded_progressive_probe_finds_motion_without_relaxing_checks(self):
        from task_generator.native_push import probe_push_candidate
        from task_generator.native_context import open_native_context
        source=json.loads(Path(os.environ['NATIVE_PUSH_SOURCE_RESULT']).read_text());request=source['request']
        policy=json.loads(Path(request['policy']['path']).read_text());rows=[]
        for ref in source['evidence_registry'].values():
            try:value=json.loads(Path(ref['path']).read_text())
            except (UnicodeDecodeError,json.JSONDecodeError):continue
            if not isinstance(value,dict) or not value.get('check_id','').endswith('.push'):continue
            measured=value.get('measurement',{}).get('native_geometry_witness',{}).get('candidate_measurement',{})
            if measured.get('status')=='unknown':rows.append((value['check_id'],measured))
        self.assertTrue(rows,'actual source must contain a missed local push')
        with open_native_context(request['build_manifest'],request['runtime_lock'],request['seed'],policy['profile'],artifact_root=request['artifact_root']) as context:
            saved=context.data.qpos.copy();results=[]
            for cid,measurement in rows:
                condition=next(c for c in context.config['definition']['goal']['conditions'] if c['id']==cid[len('oracle.'):].removesuffix('.push'))
                attempts=[a for a in measurement['attempts'] if a.get('judgment',{}).get('force_contact_observed')][:4]
                for attempt in attempts:
                    result=probe_push_candidate(context,condition,attempt['candidate'],attempt['ik'],attempt['local_destination_ik'],parameters=context.profile['kinematics'],protocol=context.profile['native_measurement_plan']['search']['push_probe'],heartbeat=lambda:None)
                    results.append(result)
                    self.assertEqual(context.data.qpos.tolist(),saved.tolist())
                    if result['status']=='pass':
                        self.assertTrue(result['process_valid']);self.assertTrue(result['force_contact_observed'])
                        self.assertGreaterEqual(result['maximum_directed_displacement_m'],context.profile['kinematics']['position_tolerance_m'])
                        self.assertTrue(all(s['physics_pass'] for s in result['samples']))
                        self.assertGreater(len(result['probe']['policy_actions']),1)
                        break
                if any(r['status']=='pass' for r in results):break
            self.assertTrue(any(r['status']=='pass' for r in results),'bounded real controller search must demonstrate qualifying motion')
