"""Native source-factory gate, run only by the scene/resource coordinator.

TG_TOOLHANG_SOURCE_PARENT must name an actual exported source scene XML.
This compiles objects only: no robot scene, rendering, or manipulation claim.
"""
import os
from pathlib import Path
import unittest


@unittest.skipUnless(os.environ.get('TG_TOOLHANG_SOURCE_PARENT'),'explicit native source parent XML required')
class NativeToolHangFactoryTests(unittest.TestCase):
    def test_exact_factories_compile_without_sdk_registration_or_replacement(self):
        import numpy as np
        import robosuite.models.objects as sdk
        from runtime_plugins.tg_generated_env.source_factories import compile_source_toolhang
        from runtime_plugins.tg_generated_env.native_domain import native_physical_geoms
        source=Path(os.environ.get('TG_TOOLHANG_SOURCE_DIR','.superpowers/sdd/execution-plan/source-cache/toolhang'))
        before=dict(vars(sdk))
        env=compile_source_toolhang(source,os.environ['TG_TOOLHANG_SOURCE_PARENT'])
        self.assertEqual(set(before),set(vars(sdk)))
        self.assertTrue(all(vars(sdk)[key] is value for key,value in before.items()))
        model=env.sim.model._model;data=env.sim.data._data
        self.assertEqual(model.njnt,3);self.assertEqual(model.nq,21)
        self.assertTrue(np.all(model.jnt_type==0))
        self.assertTrue(np.all(np.isfinite(data.qpos)))
        self.assertTrue(np.all(np.isfinite(model.body_inertia)))
        for label in ('stand','frame','tool'):
            obj=getattr(env,label);bid=int(model.body(obj.root_body).id)
            self.assertTrue(type(obj).__module__.startswith('runtime_plugins.tg_generated_env._source_'))
            geoms=native_physical_geoms(model,bid)
            self.assertGreater(sum(float(model.body_mass[b]) for b in {int(model.geom_bodyid[g]) for g in geoms}),0.)
            self.assertTrue(obj.contact_geoms)
        self.assertEqual(env.tool_args['friction'],(.95,.3,.1))
        self.assertEqual(env.stand_args['density'],50000.)
        for index in range(env.tool_args['ngeoms']):
            self.assertEqual(int(model.geom_condim[int(model.geom('tool_hole1_hc_'+str(index)).id)]),4)

    @unittest.skipUnless(os.environ.get('TG_TOOLHANG_EXPORTED_RECORDS'),'explicit serialized source records required')
    def test_reloaded_native_physics_matches_actual_source_model(self):
        import copy
        import hashlib
        import json
        import xml.etree.ElementTree as ET
        import mujoco
        from runtime_plugins.tg_generated_env.source_factories import compile_source_toolhang
        from runtime_plugins.tg_generated_env.procedural_asset import register_procedural_asset
        from task_generator.importers.native_check import compare_models,FIELDS
        parent_path=Path(os.environ['TG_TOOLHANG_SOURCE_PARENT'])
        source=Path(os.environ.get('TG_TOOLHANG_SOURCE_DIR','.superpowers/sdd/execution-plan/source-cache/toolhang'))
        original=compile_source_toolhang(source,parent_path)
        records_path=Path(os.environ['TG_TOOLHANG_EXPORTED_RECORDS'])
        records=json.loads(records_path.read_text())['assets']
        parent=ET.parse(parent_path).getroot();root=ET.Element('mujoco')
        root.append(copy.deepcopy(parent.find('compiler')))
        if parent.find('default') is not None:root.append(copy.deepcopy(parent.find('default')))
        asset=ET.SubElement(root,'asset');world=ET.SubElement(root,'worldbody')
        for label in ('stand','frame','tool'):
            record=records['manifest:robosuite/ToolHang/'+label]
            self.assertEqual(record['native_kind'],'object')
            cls=register_procedural_asset(record['category'],record['procedural_xml']['path'],physical_geoms=record['native_binding']['geoms'])
            obj=cls(name=label)
            for element in obj.asset:asset.append(copy.deepcopy(element))
            world.append(copy.deepcopy(obj.get_obj()))
        reloaded=mujoco.MjModel.from_xml_string(ET.tostring(root,encoding='unicode'))
        fields=tuple(dict.fromkeys(FIELDS+('geom_condim','geom_solmix','geom_priority','dof_damping','dof_armature','body_gravcomp')))
        report=compare_models(original.sim.model._model,reloaded,fields=fields)
        report.update(scope='actual_pinned_source_objects_vs_serialized_reloaded_native_physics',mujoco_version=mujoco.__version__,candidate_records_sha256=hashlib.sha256(records_path.read_bytes()).hexdigest(),qualified=False,production_enabled=False)
        if os.environ.get('TG_TOOLHANG_NATIVE_REPORT'):
            target=Path(os.environ['TG_TOOLHANG_NATIVE_REPORT']);self.assertFalse(target.exists());target.write_text(json.dumps(report,indent=2)+'\n')
        self.assertEqual(report['status'],'pass',report)


if __name__=='__main__':unittest.main()
