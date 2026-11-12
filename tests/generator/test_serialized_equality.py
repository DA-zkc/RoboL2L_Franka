import unittest
import xml.etree.ElementTree as ET


class SerializedEqualityTests(unittest.TestCase):
    def test_benchmark_joint_values_use_actual_qpos_addresses(self):
        from types import SimpleNamespace
        from runtime_plugins.tg_generated_env.native_domain import benchmark_joint_values
        env=SimpleNamespace(sim=SimpleNamespace(model=SimpleNamespace(joint_name2id=lambda name:{'device_knob':1,'device_burner':0}[name])))
        model=SimpleNamespace(jnt_qposadr=[3,1]);data=SimpleNamespace(qpos=[0,-.88,0,-.005])
        profile={'benchmark_goal':{'joint_refs':['device_knob','device_burner']}}
        self.assertEqual(benchmark_joint_values(env,model,data,profile),{'device_knob':-.88,'device_burner':-.005})
        self.assertIsNone(benchmark_joint_values(env,model,data,{}))
