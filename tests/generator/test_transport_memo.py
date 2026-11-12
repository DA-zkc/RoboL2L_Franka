import copy,unittest

class TransportMemoTests(unittest.TestCase):
    def test_actual_dependency_key_reuses_unrelated_stage_changes_without_promoting_unknown(self):
        from task_generator.target_continuation import TransportMemo
        memo=TransportMemo();calls=[];grasp={'qpos':[0.,1.],'candidate':{'candidate_id':'same'}};pose={'position_m':[0.,0.,1.],'rotation':[1.,0.,0.,0.,1.,0.,0.,0.,1.]};parameters={'cap':.003,'pairs':[[1,2,.001]]}
        original=copy.deepcopy((grasp,pose,parameters))
        def run():calls.append(1);return {'status':'unknown','samples_checked':12,'path':{'qpos':[1,2]}}
        first=memo.measure('object',grasp,pose,parameters,run)
        # Full-stage identity is intentionally not an input: transport sees
        # unchanged predecessor scene, not unrelated final target coordinates.
        second=memo.measure('object',copy.deepcopy(grasp),copy.deepcopy(pose),copy.deepcopy(parameters),run)
        self.assertEqual(len(calls),1);self.assertEqual(second['status'],'unknown');first['path']['qpos'][0]=999
        self.assertEqual(second['path']['qpos'],[1,2]);self.assertEqual((grasp,pose,parameters),original)
        changed=copy.deepcopy(grasp);changed['qpos'][0]=.1;memo.measure('object',changed,pose,parameters,run)
        changed_pose=copy.deepcopy(pose);changed_pose['position_m'][2]=1.1;memo.measure('object',grasp,changed_pose,parameters,run)
        changed_parameters=copy.deepcopy(parameters);changed_parameters['pairs'][0][2]=.0005;memo.measure('object',grasp,pose,changed_parameters,run)
        memo.measure('other',grasp,pose,parameters,run)
        self.assertEqual(len(calls),5)
