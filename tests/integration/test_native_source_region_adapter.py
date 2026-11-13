"""Actual native fidelity and public catalog registration, never qualification."""
import copy
import json
import os
from pathlib import Path
import tempfile
import unittest


@unittest.skipUnless(os.environ.get('RUN_MUJOCO_TESTS')=='1','requires native MuJoCo')
class NativeSourceRegionAdapterTests(unittest.TestCase):
    def fixture(self,directory):
        from tests.generator.test_catalog_projection import actual
        from task_proposer.artifacts import file_ref
        from task_generator.catalog_projection import record_sha256
        n,a,_=actual();mid=next(iter(n['assets']));asset=n['assets'][mid]
        xml='<mujoco><compiler angle="radian"/><default><equality solref=".037 2"/></default><worldbody><body name="main"><geom name="g0" type="box" size=".2 .2 .01"/><site name="default_site"/><body name="moving frame"><joint name="angle" ref="-.2" range="-1.57 0"/><geom name="g1" type="sphere" size=".01" mass=".1"/></body><body name="passive frame"><joint name="passive" type="slide" ref="-.001" range="-.009 0"/><geom name="g2" type="sphere" size=".01" mass=".1"/><geom name="visual" type="cylinder" size=".1 .01" contype="0" conaffinity="0"/></body></body></worldbody><equality><joint joint1="angle" joint2="passive" polycoef="0 174 0 0 0"/></equality></mujoco>'
        region='<mujoco><worldbody><body name="source"><site name="old_region" type="box" size=".075 .075 .0025" pos="0 0 0" quat="1 0 0 0" rgba="1 1 0 0"/></body></worldbody></mujoco>'
        source=Path(directory)/'model.xml';source.write_text(xml);reference=Path(directory)/'reference.xml';reference.write_text(region)
        asset.update(procedural_xml=file_ref(source),source_hashes={str(source):file_ref(source)['sha256']},source_refs=[str(source)],native_kind='fixture')
        asset['native_binding']=dict(body='{entity}_main',geoms=['{entity}_g0','{entity}_g1','{entity}_g2'],sites=['{entity}_default_site'],joints=['{entity}_angle','{entity}_passive'])
        asset['scalar_joints']=[dict(joint_ref='{entity}_angle',joint_type='hinge',limits=[-1.57,0],axis=[0,0,1]),dict(joint_ref='{entity}_passive',joint_type='slide',limits=[-.009,0],axis=[0,0,1])]
        n['asset_roots']=[directory];ann=a['assets'][mid];ann['native_sha256']=record_sha256(asset);ann['semantics']['source_ref']=str(source)
        physical=ann['semantics']['physical_definition_ref']
        ann['semantics']['parts']=[p for p in ann['semantics']['parts'] if p['native_kind']!='joint']
        for joint,unit in [('angle','rad'),('passive','m')]:ann['semantics']['parts'].append(dict(name='{entity}_'+joint,kind='joint',affordances=[],profile_ref=physical,native_kind='joint',native_ref='{entity}_'+joint,unit=unit))
        a['profiles'][physical]['native_sha256']=record_sha256(asset)
        return n,a,mid,file_ref(reference)

    def test_actual_public_adapter_preserves_physics_constraints_and_source_bytes(self):
        import mujoco
        from task_generator.source_region_adapter import add_source_region_adapter
        from task_generator.catalog_projection import project_catalog
        from task_proposer.artifacts import read_ref
        from runtime_plugins.tg_generated_env.parts import target_state_name
        with tempfile.TemporaryDirectory() as directory:
            n,a,mid,reference=self.fixture(directory);before=copy.deepcopy((n,a));source=Path(n['assets'][mid]['procedural_xml']['path']);raw=source.read_bytes()
            result=add_source_region_adapter(n,a,mid,source_region_ref=reference,source_site='old_region',destination_body='passive frame',alias='region',support_geoms=['{entity}_g0'],destination=Path(directory)/'derived')
            self.assertEqual((n,a),before);self.assertEqual(source.read_bytes(),raw)
            asset=result['catalog']['assets'][result['manifest_id']];model=mujoco.MjModel.from_xml_path(asset['procedural_xml']['path'])
            self.assertEqual(model.neq,1);self.assertAlmostEqual(float(model.eq_solref[0,0]),.037)
            self.assertAlmostEqual(float(model.qpos0[0]),-.2);self.assertAlmostEqual(float(model.qpos0[1]),-.001)
            site=model.site('region').id;self.assertEqual(model.body(int(model.site_bodyid[site])).name,'passive frame')
            self.assertEqual(list(model.site_size[site]),[.075,.075,.0025])
            data=mujoco.MjData(model);mujoco.mj_forward(model,data);before_y=float(data.site_xpos[site,2]);data.qpos[1]-=.001;mujoco.mj_forward(model,data);self.assertNotEqual(float(data.site_xpos[site,2]),before_y)
            proof=read_ref(result['adapter']['native_fidelity']);self.assertEqual(proof['status'],'pass');self.assertFalse(proof['qualified'])
            projected=project_catalog(result['catalog'],result['annotations']);self.assertTrue(any(x['manifest_id']==result['manifest_id'] for x in projected['catalog']['assets']),projected['diagnostics'])
            self.assertEqual(target_state_name('object.region',[dict(asset,entity='object')]),'object_region')

    def test_actual_visual_geom_cannot_be_approved_even_if_metadata_lists_it(self):
        from task_generator.source_region_adapter import add_source_region_adapter
        from task_generator.catalog_projection import record_sha256
        with tempfile.TemporaryDirectory() as directory:
            n,a,mid,reference=self.fixture(directory);n['assets'][mid]['native_binding']['geoms'].append('{entity}_visual');a['assets'][mid]['native_sha256']=record_sha256(n['assets'][mid])
            with self.assertRaisesRegex(ValueError,'actual physical support'):
                add_source_region_adapter(n,a,mid,source_region_ref=reference,source_site='old_region',destination_body='passive frame',alias='region',support_geoms=['{entity}_visual'],destination=Path(directory)/'derived')

    @unittest.skipUnless(os.environ.get('TG_SOURCE_REGION_CATALOG') and os.environ.get('TG_SOURCE_REGION_XML'),'requires actual source asset and original source-region refs')
    def test_real_source_asset_uses_same_public_adapter(self):
        from task_generator.source_region_adapter import add_source_region_adapter
        from task_proposer.artifacts import file_ref,read_ref
        catalog=json.loads(Path(os.environ['TG_SOURCE_REGION_CATALOG']).read_text());annotations=json.loads(Path(os.environ['TG_SOURCE_REGION_ANNOTATIONS']).read_text())
        with tempfile.TemporaryDirectory() as directory:
            result=add_source_region_adapter(catalog,annotations,os.environ['TG_SOURCE_REGION_MANIFEST'],source_region_ref=file_ref(os.environ['TG_SOURCE_REGION_XML']),source_site=os.environ['TG_SOURCE_REGION_SITE'],destination_body=os.environ['TG_SOURCE_REGION_BODY'],alias='cook_region',support_geoms=[os.environ['TG_SOURCE_REGION_SUPPORT']],destination=Path(directory)/'derived')
            self.assertEqual(len(result['catalog']['assets']),len(catalog['assets'])+1);self.assertEqual(read_ref(result['adapter']['native_fidelity'])['status'],'pass')
