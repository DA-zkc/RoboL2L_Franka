// Every panel shares one absolute-width form. Advanced contact grasp remains a typed API.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const asset=n=>fs.readFileSync(path.join(__dirname,'../robol2l_deploy/web',n),'utf8');
assert.equal(asset('index.html').match(/id="gripper-control"/g).length,1);
assert.doesNotMatch(asset('index.html'),/id="(?:exp-release-gripper|gripper-read|open-gripper)"/);
assert.doesNotMatch(asset('experiment.js'),/manual\/release-gripper/);
