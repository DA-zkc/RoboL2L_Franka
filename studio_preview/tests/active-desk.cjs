// Exercise the active-run desk without opening an operator lease.
const assert=require("node:assert/strict");
module.exports=async function activeDesk(browser,base){
  const p=await browser.newPage(),writes=[],errors=[];
  p.on("pageerror",e=>errors.push(e.message));
  await p.route("**/*",async r=>{
    const url=new URL(r.request().url());
    if(r.request().method()!=="GET"){writes.push(url.pathname);return r.abort();}
    if(url.origin!==base && url.protocol!=="blob:")return r.abort();
    if(url.pathname==="/api/status")return r.fulfill({json:{owner:"fixture", sampled:Date.now()/1000,capabilities:{synthetic:true,motion_enabled:false,cameras:["global","wrist"]},
      experiment:{session_id:"demo-001",goal:"Move the yellow block into the matching opening. ".repeat(16),criteria:"The block lands inside.",attempts:3,status:"generating",busy:true,reason:"robot_reset_verified",events:[{status:"generating",time:10}]}}});
    if(url.pathname==="/api/activity")return r.fulfill({json:{owner:"fixture",activity:{session_id:"demo-001",phase:"generate",started_s:10,time:Date.now()/1000,tool:"write_program"}}});
    return r.continue();
  });
  try{
    for(const width of [1440,820,390,320]){
      await p.setViewportSize({width,height:width<500?844:950});await p.goto(base);
      await p.getByRole("heading",{name:"Generating",exact:true}).waitFor();
      assert.match(await p.locator(".attempts").innerText(),/3 \/ 8/);
      await p.waitForFunction(()=>document.querySelector("#activity")?.innerText.includes("write_program"));
      assert.doesNotMatch(await p.locator("#task").innerText(),/robot.reset.verified|Inspect blocker/i);
      assert.ok(await p.locator("[data-run-action=end]").isDisabled());
      assert.ok(await p.getByRole("button",{name:"Open gripper",exact:true}).isDisabled());
      await p.getByRole("button",{name:"Full brief"}).click();assert.match(await p.locator("#details").innerText(),/lands inside/);
      await p.keyboard.press("Escape");
      await p.locator("[data-controls]").click();assert.match(await p.locator("#details").innerText(),/end the experiment now/i);
      await p.keyboard.press("Escape");
      await p.getByRole("button",{name:"Correct the scene"}).click();
      assert.ok(await p.locator("#studio-width-form button[type=submit]").isDisabled());
      await p.locator("#frame").waitFor({state:"visible"});
      await p.getByRole("button",{name:"Close scene controls"}).click();
      await p.locator("[data-inspect-versions]").click();
      await p.locator("#revision").waitFor();
      assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),"active desk overflow "+width);
      if(process.env.STUDIO_SCREENSHOTS && [390,1440].includes(width)){
        await p.locator("#frame").waitFor({state:"visible"});await p.evaluate(()=>window.scrollTo(0,0));
        await p.screenshot({path:process.env.STUDIO_SCREENSHOTS+"/running-"+width+".png"});
      }
    }
    assert.deepEqual(writes,[]);assert.deepEqual(errors,[]);
  }finally{await p.close();}
}
