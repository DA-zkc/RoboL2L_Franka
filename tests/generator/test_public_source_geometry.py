"""Actual source poses and functional axes are usable public data, not claims."""
import copy
from pathlib import Path
import tempfile
import unittest
from task_proposer.artifacts import seal
from task_generator.proposal_inputs import source_parameter_annotations


class PublicSourceGeometryTests(unittest.TestCase):
    def records(self,root):
        proof=seal(root,dict(source_checker='source_spatial_checker',source_checker_result=True,source_poses=dict(left=dict(position_m=[1,2,3],quaternion_wxyz=[1,0,0,0]),right=dict(position_m=[1.4,2,3.2],quaternion_wxyz=[1,0,0,0])),private_trace='do not disclose',source_parent_xml=dict(path='/private/source.xml',sha256='a'*64),adapter_scope='spatial check only; stability pending'))
        assets={}
        for name,pose in [('support_left',[1,2,3]),('support_right',[1.4,2,3.2])]:
            assets[name]=dict(asset_ref='asset:'+name,native_kind='fixture',preassembled_evidence=proof,source_native_pose=dict(position_m=pose,quaternion_wxyz=[1,0,0,0]),native_binding=dict(body='{entity}_root',joints=[],geoms=['{entity}_shaft'],sites=['{entity}_mount']),measured_source_sites={'{entity}_mount':[.1,.2,.3]})
        assets['support_right'].update(measured_source_shaft=dict(shaft_geom='{entity}_shaft',shaft_axis=1,geom_type=6,geom_size_m=[.01,.2,.01]),measured_source_geoms={'{entity}_shaft':dict(type=6,size=[.01,.2,.01],position_m=[0,0,.1],rotation=[[1,0,0],[0,1,0],[0,0,1]])})
        native=dict(assets=assets,profiles={});annotations=dict(revision='unit',profiles={key:dict(native_kind='asset',native_ref=key,profile={}) for key in assets})
        return native,annotations

    def test_preassembly_contains_verified_numeric_installation_and_functional_axes(self):
        with tempfile.TemporaryDirectory() as tmp:
            n,a=self.records(Path(tmp));before=copy.deepcopy((n,a));out=source_parameter_annotations(n,a)
            p=out['profiles']['support_right']['profile']['parameters'];installation=p['source_preassembly']
            self.assertEqual(installation['status'],'source_spatial_check_passed')
            self.assertEqual(p['source_native_pose']['position_m'],[1.4,2,3.2])
            members={r['asset_ref']:r for r in installation['fixed_support_members']}
            rel=members['asset:support_right']['pose_in_anchor_frame']
            for actual,want in zip(rel['position_m'],[.4,0,.2]):self.assertAlmostEqual(actual,want)
            shaft=p['source_functional_geometry']['shaft']
            self.assertEqual(shaft['axis_in_asset_frame'],[0,1,0]);self.assertEqual(shaft['position_m'],[0,0,.1])
            self.assertNotIn('private_trace',str(p));self.assertNotIn('/private/source.xml',str(p));self.assertNotIn(str(tmp),str(p))
            self.assertEqual((n,a),before)

    def test_missing_preassembly_pose_returns_unknown_diagnostic_without_guessing(self):
        with tempfile.TemporaryDirectory() as tmp:
            n,a=self.records(Path(tmp));del n['assets']['support_right']['source_native_pose']
            p=source_parameter_annotations(n,a)['profiles']['support_left']['profile']['parameters']
            self.assertEqual(p['source_preassembly']['status'],'unknown')
            self.assertIn('source_pose_missing',p['source_preassembly']['reason'])
            self.assertNotIn('fixed_support_members',p['source_preassembly'])

    def test_rotated_anchor_transform_is_not_reset_to_world_axes(self):
        import math
        with tempfile.TemporaryDirectory() as tmp:
            n,a=self.records(Path(tmp));q=[math.sqrt(.5),0,0,math.sqrt(.5)]
            n['assets']['support_left']['source_native_pose']['quaternion_wxyz']=q
            n['assets']['support_right']['source_native_pose']['position_m']=[1,2.4,3]
            proof=seal(Path(tmp),dict(source_checker='spatial',source_checker_result=True,source_poses={name:asset['source_native_pose'] for name,asset in n['assets'].items()}))
            for asset in n['assets'].values():asset['preassembled_evidence']=proof
            p=source_parameter_annotations(n,a)['profiles']['support_right']['profile']['parameters']
            members={m['asset_ref']:m for m in p['source_preassembly']['fixed_support_members']}
            relative=members['asset:support_right']['pose_in_anchor_frame']
            for actual,want in zip(relative['position_m'],[.4,0,0]):self.assertAlmostEqual(actual,want)
            for actual,want in zip(relative['quaternion_wxyz'],[math.sqrt(.5),0,0,-math.sqrt(.5)]):self.assertAlmostEqual(actual,want)

    def test_tampered_preassembly_evidence_is_not_promoted_as_source_fact(self):
        with tempfile.TemporaryDirectory() as tmp:
            n,a=self.records(Path(tmp));Path(n['assets']['support_left']['preassembled_evidence']['path']).write_text('{}')
            with self.assertRaisesRegex(ValueError,'hash mismatch'):source_parameter_annotations(n,a)
