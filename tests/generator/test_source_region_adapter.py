import copy
import unittest
import xml.etree.ElementTree as ET


SOURCE='<mujoco><worldbody><body name="source"><site name="region" type="box" pos="0 0 0" quat="1 0 0 0" size=".075 .075 .0025" rgba="1 1 0 0"/></body></worldbody></mujoco>'
DEST='<mujoco><worldbody><body name="root"><geom name="support" type="box" size=".5 .5 .1"/><body name="moving frame"><joint name="passive" type="slide" axis="0 0 -1" range="-.01 0"/><geom name="visual" type="sphere" size=".01" contype="0" conaffinity="0"/></body></body></worldbody><equality><joint joint1="passive" polycoef="0 1 0 0 0"/></equality></mujoco>'


class SourceRegionAdapterTests(unittest.TestCase):
    def test_copies_exact_source_site_and_keeps_every_original_element(self):
        from task_generator.source_region_adapter import measurement_region_xml
        raw,proof=measurement_region_xml(DEST,SOURCE,source_site='region',destination_body='moving frame',site_name='cook_region')
        tree=ET.fromstring(raw);site=tree.find('.//site');expected=ET.fromstring(SOURCE).find('.//site').attrib.copy();expected['name']='cook_region'
        self.assertEqual(site.attrib,expected)
        tree.find('.//body[@name="moving frame"]').remove(site)
        self.assertEqual(ET.tostring(tree),ET.tostring(ET.fromstring(DEST)))
        self.assertEqual(proof['change'],'add_one_nonphysical_measurement_site')
        self.assertFalse(proof['task_validity_validated'])

    def test_missing_ambiguous_or_duplicate_names_reject_without_fallback(self):
        from task_generator.source_region_adapter import measurement_region_xml
        for destination,body,name in [(DEST,'missing','new'),(DEST.replace('</worldbody>','<body name="moving frame"/></worldbody>'),'moving frame','new'),(DEST.replace('</body></worldbody>','<site name="new"/></body></worldbody>'),'moving frame','new')]:
            with self.subTest(destination=destination,body=body),self.assertRaises(ValueError):measurement_region_xml(destination,SOURCE,source_site='region',destination_body=body,site_name=name)

    def test_implicit_site_geometry_cannot_silently_inherit_different_defaults(self):
        from task_generator.source_region_adapter import measurement_region_xml
        for old,new in [(' type="box"',''),(' size=".075 .075 .0025"',''),(' quat="1 0 0 0"',''),(' pos="0 0 0"',''),('type="box"','class="custom" type="box"')]:
            with self.subTest(old=old),self.assertRaises(ValueError):measurement_region_xml(DEST,SOURCE.replace(old,new),source_site='region',destination_body='moving frame',site_name='new')

    def test_public_catalog_projection_contains_derived_site_with_original_asset_retained(self):
        from task_generator.source_region_adapter import register_region_records
        from task_generator.catalog_projection import project_catalog,record_sha256
        from tests.generator.test_catalog_projection import actual
        n,a,_=actual();before=copy.deepcopy((n,a));mid=next(iter(n['assets']));parent=n['assets'][mid]
        ref=dict(path='/explicit/generated/model.xml',sha256='a'*64)
        result=register_region_records(n,a,mid,xml_ref=ref,source_files=[ref],source_region_ref=dict(path='/explicit/source/region.xml',sha256='b'*64),source_site='region',destination_body='moving frame',alias='cook_region',support_geoms=[parent['native_binding']['geoms'][0]],fidelity_ref=dict(path='/explicit/proof.json',sha256='c'*64))
        self.assertEqual((n,a),before);self.assertEqual(result['catalog']['assets'][mid],parent)
        derived=result['manifest_id'];self.assertNotEqual(derived,mid);self.assertEqual(len(result['catalog']['assets']),len(n['assets'])+1)
        self.assertNotEqual(result['catalog']['assets'][derived]['category'],parent['category'])
        p=project_catalog(result['catalog'],result['annotations']);asset=next(x for x in p['catalog']['assets'] if x['manifest_id']==derived)
        self.assertEqual(asset['status'],'buildable');self.assertEqual(result['catalog']['assets'][derived]['calibration_status'],'pending');self.assertIn('cook_region',{x['name'] for x in asset['parts']})
        self.assertEqual(result['annotations']['assets'][derived]['native_sha256'],record_sha256(result['catalog']['assets'][derived]))

    def test_visual_or_missing_support_geometry_is_not_a_physical_capability(self):
        from task_generator.source_region_adapter import register_region_records
        from tests.generator.test_catalog_projection import actual
        n,a,_=actual();mid=next(iter(n['assets']));ref=dict(path='/explicit/model.xml',sha256='a'*64)
        with self.assertRaisesRegex(ValueError,'physical support'):
            register_region_records(n,a,mid,xml_ref=ref,source_files=[ref],source_region_ref=ref,source_site='source',destination_body='body',alias='region',support_geoms=['{entity}_visual'],fidelity_ref=ref)
