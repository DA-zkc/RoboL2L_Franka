import copy
import tempfile
import unittest
from pathlib import Path
from acv.task_family import validate
from tests.family_helpers import family


class TaskFamilyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.value = family(Path(self.temp.name))

    def test_exact_registered_fifteen_seed_family(self):
        self.assertEqual(validate(self.value), self.value)

    def test_seed_count_duplicates_and_player_seed_mismatch(self):
        bad = copy.deepcopy(self.value); bad["seed_variants"].pop()
        with self.assertRaises(ValueError): validate(bad)
        bad = copy.deepcopy(self.value); bad["seed_variants"][1]["seed"] = 51
        with self.assertRaises(ValueError): validate(bad)
        with self.assertRaises(ValueError): validate(self.value, seeds=list(range(50, 65)))

    def test_seed_cannot_change_type_goal_or_object_assets(self):
        for key, value in (("task_type", "opening"), ("goal", "move another target"), ("objects", {"bowl": "cup"})):
            bad = copy.deepcopy(self.value); bad["seed_variants"][0][key] = value
            with self.assertRaisesRegex(ValueError, "cannot change"): validate(bad)

    def test_large_pose_changes_and_nonfinite_values_reject(self):
        for key, vec in (("position_m", [1, 0, 0.8]), ("rpy_deg", [0, 0, 30]), ("position_m", [float("nan"), 0, 0])):
            bad = copy.deepcopy(self.value); bad["seed_variants"][0]["poses"]["bowl"][key] = vec
            with self.assertRaises(ValueError): validate(bad)

    def test_false_registration_receipt_and_changed_bytes_reject(self):
        bad = copy.deepcopy(self.value); bad["goal"] = "different complete goal"
        for row in bad["seed_variants"]: row["goal"] = bad["goal"]
        with self.assertRaisesRegex(ValueError, "exact 15"): validate(bad)
        Path(self.value["registration_evidence"][0]["path"]).write_text('{}')
        with self.assertRaisesRegex(ValueError, "changed"): validate(self.value)

    def test_frozen_task_identity_is_checked(self):
        with self.assertRaisesRegex(ValueError, "task mismatch"):
            validate(self.value, task={"benchmark": "libero-pro", "suite": "family", "task_id": 99})
