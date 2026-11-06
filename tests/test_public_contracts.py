"""Neutral public references retain callable interfaces, not historical solutions."""
from pathlib import Path
import re
import unittest


PROMPTS = Path(__file__).resolve().parents[1] / "player/prompts"


class PublicContractTests(unittest.TestCase):
    def test_core_call_signatures_and_public_return_fields_are_present(self):
        text = (PROMPTS / "api-contract.md").read_text(encoding="utf-8")
        signatures = (
            "get_task_context()", "get_observation(camera_names=None)", "get_robot_state()",
            "segment_text(camera_name, text)", "segment_points(camera_name, points_px)",
            'mask_to_point_cloud(mask, camera_name, target_frame="robot_base")',
            "crop_point_cloud(point_cloud, lower_xyz, upper_xyz)", "estimate_geometry(point_cloud)",
            'generate_grasps(camera_name, mask, backend="contact-graspnet", max_candidates=5)',
            'select_grasp(grasps, strategy="top_down")',
            "localize_object(query, *, camera_name=None, target_frame=None)",
            'solve_ik(target_pose, seed_joints=None, *, arm="primary", backend=None)',
            'plan_motion(goal, start_joints=None, *, arm="primary", strategy=None)',
            "plan_synchronized_motion(targets, strategy=None)", "step(action)",
            "execute_trajectory(trajectory, stop_on_termination=True)",
            'move_to_joints(target, tolerance=0.01, max_steps=120, *, arm="primary")',
            'move_to_pose(target_pose, tolerance=0.01, max_steps=120, *, arm="primary", strategy=None)',
            "move_synchronized(targets, tolerance=0.01, max_steps=120, strategy=None)",
            'set_gripper(position, *, arm="primary")', "set_grippers(positions)",
            'open_gripper(*, arm="primary")', 'close_gripper(*, arm="primary")',
            'go_home(*, arm="primary")',
        )
        for signature in signatures:
            with self.subTest(signature=signature):
                self.assertIn("`" + signature + "`", text)
        for field in ("segmentations", "end_effector_poses", "gripper_positions", "joint_positions",
                      "geometry", "extents", "grasps", "width_m", "steps_executed", "final_observation"):
            self.assertIn("`" + field + "`", text)
        self.assertIn('ArmCommand(mode, target, gripper_position=None, embodiment="robosuite")', text)
        self.assertIn("embodiment=get_robot_state().embodiment", text)
        self.assertIn("mappings keyed by arm name", text)
        self.assertIn("quaternion_wxyz", text)
        self.assertIn("rpy_deg", text)

    def test_contracts_exclude_historical_examples_and_external_read_routes(self):
        for name in ("api-contract.md", "artifact-contract.md"):
            with self.subTest(name=name):
                text = (PROMPTS / name).read_text(encoding="utf-8")
                for marker in ("libero_10_swap", "libero_goal_swap", "libero_object_swap",
                               "drawer_utensil_sort", "0.669", "0.933", "0.24 rad",
                               "three consecutive calls", "12%", "outputs/runs/LATEST",
                               ".claude/skills", "api-reference.md", "run-artifacts.md",
                               "check_batch_equivalence.py", "cap-harness run ", "Measured on"):
                    self.assertNotIn(marker, text)
                self.assertIsNone(re.search(r"task_\d+|https?://|\]\(", text))
                self.assertIn("510b4ff8232e8f0626a50f9e8a6e7680fb042ca2", text)
                self.assertIsNotNone(re.search(r"`[0-9a-f]{64}`", text))

    def test_artifacts_distinguish_task_success_infrastructure_and_missing_results(self):
        text = (PROMPTS / "artifact-contract.md").read_text(encoding="utf-8")
        for name in ("outcome.json", "source/program-result.json", "trace/events.jsonl",
                     "media/keyframes/", "media/video-index.json", "results.jsonl",
                     "program_ok", "task_success", "harness_error", "provider_error",
                     "user_interrupt", "finalization_errors", "unattributed_s"):
            self.assertIn(name, text)
        self.assertIn("only part of the assigned seed set", text)
        self.assertIn("both `program_ok` and `task_success` are true", text)

    def test_every_player_prompt_source_excludes_historical_task_cases(self):
        # Check every assembled component, including the protocol overlay: checking
        # only API references would miss historical anecdotes in instructions.
        for path in PROMPTS.glob("*.md"):
            with self.subTest(name=path.name):
                text = path.read_text(encoding="utf-8")
                for marker in ("libero_goal_swap", "libero_10_swap", "libero_object_swap",
                               "On `libero", "each ran fifteen seeds", "addendum 7"):
                    self.assertNotIn(marker, text)
                self.assertIsNone(re.search(r"\btask [0-9]+\b", text))


if __name__ == "__main__":
    unittest.main()
