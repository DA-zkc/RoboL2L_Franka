import test from 'node:test';
import assert from 'node:assert/strict';
import {actionIssue} from '../static/adapt.mjs';
for(const [code,label,route] of [
  ['safety_interlock: station_busy','Station busy','desk'],['cap_session_busy','Station busy','desk'],
  ['desk_credentials_missing','Desk sign-in required','manual'],['desk_authentication_failed','Desk sign-in required','manual'],
  ['desk_fci_inactive','Check Franka Desk','manual'],['desk_brakes_locked','Safety check required','safety'],
  ['manual_hand_programming','Programming mode','manual'],['manual_hand_requires_stationary_arm','Gripper unavailable','manual'],
  ['panel_lease_expired','Control session changed','manual'],['fixed_initial_gripper_missing_save_position_again','Check the starting pose','hardware/poses'],
  ['model_configuration','Check model settings','library'],['setup_changed_review_again','Review experiment setup','desk'],
  ['desk_action_outcome_unknown','Outcome unconfirmed','tools/diagnostics'],['Failed to fetch','Outcome unconfirmed','tools/diagnostics'],
  ['new_runtime_code','Action needs attention','tools/diagnostics']]){
  test(code,()=>{const [title,hint,where]=actionIssue(Error(code));assert.equal(title,label);assert.equal(where,route);assert.ok(hint.length>25);});
}
