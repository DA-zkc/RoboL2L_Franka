const assert=require("node:assert/strict");

module.exports=async function endWithoutDesk(browser,op){
  const p=await browser.newPage();
  const session="fixture-run", writes=[];
  let status="waiting_reset", booted=false;
  try {
    await p.route("**/api/**",async r=>{
      const req=r.request(), path=new URL(req.url()).pathname;
      const reply=(json,code=200)=>r.fulfill({status:code,headers:{"X-Runtime-Id":"fixture-owner"},json});
      if(path==="/api/hardware/session"){booted=true;return reply({session_id:"fixture-runtime",page_handoff:true});}
      if(path.includes("/page/"))return reply({error:"panel_release_pending"},409);
      if(path==="/api/status")return reply({owner:"fixture-owner",generation:4,sampled:Date.now()/1000,
        experiment:{session_id:session,status,attempts:3,busy:false},capabilities:{synthetic:true}});
      if(path==="/api/hardware/desk-operation" && req.postDataJSON()?.action==="status")return reply({ok:false});
      if(req.method()!=="GET"){
        writes.push(path);
        if(path==="/api/hardware/experiment/end"){
          assert.deepEqual(req.postDataJSON(),{session_id:session});
          const h=req.headers();
          assert.equal(h["x-runtime-id"],"fixture-owner");assert.equal(h["x-session-id"],"fixture-runtime");
          assert.equal(h["x-experiment-id"],session);assert.equal(h["x-job-generation"],"4");
          assert.equal(h["x-control-page"],undefined);
          status="stopped";return reply({status});
        }
      }
      return reply({});
    });
    await p.goto(op+"/studio#desk");
    const end=p.getByRole("button",{name:"End experiment",exact:true});
    await end.waitFor();
    assert.ok(booted);assert.equal(await p.evaluate(()=>window.studioLeaseReady()),false);
    for(const btn of ["Open gripper","Reset","Reset and continue"])
      assert.ok(await p.getByRole("button",{name:btn,exact:true}).isDisabled());
    assert.ok(await end.isEnabled());
    p.once("dialog",d=>d.dismiss());await end.click();assert.deepEqual(writes,[]);
    p.once("dialog",d=>d.accept());await end.click();
    await p.getByRole("heading",{name:"New experiment",exact:true}).waitFor();
    assert.deepEqual(writes,["/api/hardware/experiment/end"]);
  } finally {await p.close();}
};
