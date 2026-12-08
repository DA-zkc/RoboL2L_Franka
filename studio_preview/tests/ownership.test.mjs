import test from 'node:test';
import assert from 'node:assert/strict';
import {ownershipView} from '../static/ownership.mjs';
test('device token ownership is independent of Programming and gripper availability',()=>{
  const s={owner:'same',sampled:10,capabilities:{},experiment:{}};
  const sample={owner:'same',at:9500,data:{operating_mode:'Programming'}};
  for(const [status,held,label] of [['this_session',true,'Studio holds control'],['unowned',false,'No control holder'],['other_session',false,'Another session holds control'],['unknown',null,'Control unverified'],['this_session',false,'Control unverified']]){
    const d={...sample,data:{...sample.data,control_status:status,has_control:held}};
    assert.equal(ownershipView(d,s,true,10000)[0],label);
    for(const params of [[d,s,false,10000],[{...d,at:0},s,true,10000],[d,{...s,owner:'new'},true,10000],[d,{...s,hand_busy:true},true,10000],[d,{...s,sampled:0},true,10000]]){
      assert.equal(ownershipView(...params)[0],'Control unverified');
    }
  }
});
