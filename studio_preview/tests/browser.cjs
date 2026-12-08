const { chromium } = require("playwright"),
  assert = require("node:assert/strict"),
  { spawn } = require("node:child_process"),
  readline = require("node:readline"),
  fs = require("node:fs");
const root = require("node:path").resolve(__dirname, "../.."),
  child = spawn(
    process.env.STUDIO_PYTHON || "python3",
    ["-B", "studio_preview/tests/fixture.py"],
    {
      cwd: root,
      env: { ...process.env, PYTHONPATH: "." },
      stdio: ["pipe", "pipe", "inherit"],
    },
  );
(async () => {
  let browser;
  try {
    const [native, preview] = await new Promise((ok, no) => {
      readline
        .createInterface({ input: child.stdout })
        .once("line", (l) => ok(JSON.parse(l)));
      child.once("exit", (c) => no(Error("fixture exited " + c)));
    });
    const base = "http://127.0.0.1:" + preview,
      op = "http://127.0.0.1:" + native;
    for (const meth of ["POST", "PUT", "PATCH", "DELETE"])
      for (const endpoint of [
        "/api/hardware/experiment/start",
        "/api/hardware/page/open",
        "/api/status",
      ])
        assert.equal(
          (await fetch(base + endpoint, { method: meth })).status,
          405,
        );
    assert.equal(
      (await fetch(base + "/api/hardware/device-reading")).status,
      404,
    );
    browser = await chromium.launch({ headless: true });
    const p = await browser.newPage(),
      errors = [],
      writes = [];
    p.on("pageerror", (e) => errors.push(e.message));
    p.on("request", (r) => {
      if (r.method() !== "GET") writes.push(new URL(r.url()).pathname);
    });
    await p.route("**/*", (r) => {
      const u = new URL(r.request().url());
      return [op, base].includes(u.origin) || u.protocol === "blob:"
        ? r.continue()
        : r.abort();
    });
    const cameraIds = ["frame-global", "frame-wrist"];
    const waitForBothViews = () => p.waitForFunction(ids => ids.every(id => {
      const img = document.getElementById(id);
      return img && !img.hidden && img.complete && img.naturalWidth > 0;
    }), cameraIds);
    // A running older server may still have the prior asset list.
    for (const file of ["controls.mjs", "maintenance.mjs"])
      await p.route("**/" + file, r => r.fulfill({status: 404, body: ""}));
    await p.goto(base + "/#calibration");
    await p.locator('#nav a[href="#calibration"][aria-current="page"]').waitFor();
    await waitForBothViews();
    for (const file of ["controls.mjs", "maintenance.mjs"]) await p.unroute("**/" + file);
    for (const w of [1440, 820, 390, 320]) {
      await p.setViewportSize({ width: w, height: w < 500 ? 844 : 940 });
      await p.goto(base);
      await p.waitForFunction(
        () =>
          document.querySelector("#connection")?.textContent ===
          "Software fixture",
      );
      for (const room of [
        "desk",
        "manual",
        "history",
        "hardware",
        "calibration",
        "safety",
        "library",
        "tools",
        "guide",
      ]) {
        await p.evaluate((h) => (location.hash = h), room);
        await p.waitForFunction(() =>
          document.title.endsWith(" · Franka Studio"),
        );
        if (room === "calibration") {
          await waitForBothViews();
          const [global, wrist] = await Promise.all(cameraIds.map(id =>
            p.locator("#" + id).boundingBox()));
          if (w === 1440) assert.equal(global.y, wrist.y);
          if (w <= 390) assert.ok(global.y + global.height <= wrist.y);
        }
        assert.ok(await p.locator("h1").isVisible());
        assert.ok(
          await p.evaluate(
            () => document.documentElement.scrollWidth <= innerWidth + 1,
          ),
          "overflow at " + w + "/" + room,
        );
        assert.ok(
          !/[\u4e00-\u9fff]/.test(await p.locator("body").innerText()),
          "untranslated fixture copy " + room,
        );
      }
      await p.evaluate(() => (location.hash = "desk"));
      await p.locator("[data-draft=goal]").fill("Inspect the cube.");
      await p
        .locator("[data-draft=criteria]")
        .fill("Record its observed state.");
      await p.locator("[data-meta=with]").click();
      await p.locator("[data-draft=lib]").selectOption("Example reference");
      await p.locator("[data-draft=speed]").fill("0.08");
      await p.locator("[data-meta=without]").click();
      assert.equal(await p.locator("[data-draft=speed]").inputValue(), "0.08");
      await p.locator("[data-review]").click();
      assert.ok(
        await p
          .getByRole("button", { name: "Start experiment", exact: true })
          .isDisabled(),
      );
      await p.locator("[data-close]").click();
      if (process.env.STUDIO_SCREENSHOTS && [390, 1440].includes(w)) {
        fs.mkdirSync(process.env.STUDIO_SCREENSHOTS, { recursive: true });
        await p.locator("#frame").waitFor({ state: "visible" });
        await p.evaluate(() => window.scrollTo(0, 0));
        await p.screenshot({
          path: process.env.STUDIO_SCREENSHOTS + "/desk-" + w + ".png",
        });
      }
    }
    await p.evaluate(() => (location.hash = "calibration"));
    await waitForBothViews();
    const wristRgb = "**/api/frame?camera=wrist&channel=rgb";
    await p.route(wristRgb, r => r.fulfill({status: 503, body: ""}));
    await p.waitForFunction(() => document.querySelector("#frame-wrist").hidden &&
      document.querySelector("#frame-wrist-note").innerText.includes("Retrying"));
    const lastGlobal = await p.locator("#frame-global").getAttribute("src");
    await p.waitForFunction(old => {
      const img = document.querySelector("#frame-global");
      return !img.hidden && img.src !== old && img.naturalWidth > 0;
    }, lastGlobal);
    await p.unroute(wristRgb);
    await waitForBothViews();
    await p.evaluate(() => (location.hash = "history"));
    await p.locator("[data-run]").first().click();
    await p.getByText("v00 · completion unverified", { exact: true }).click();
    await p.getByText("c001 · finished", { exact: true }).click();
    await p.getByText("Execution trace · 1 calls", { exact: true }).click();
    await p.locator("[data-call]").click();
    await p.waitForFunction(() =>
      document
        .querySelector("#modal-body pre")
        ?.innerText.includes("demo-call"),
    );
    await p.locator("[data-close]").click();
    const zip = await fetch(base + "/api/export?id=demo-001");
    assert.equal(zip.headers.get("content-type"), "application/zip");
    assert.equal(
      Buffer.from(await zip.arrayBuffer())
        .subarray(0, 2)
        .toString(),
      "PK",
    );
    await p.route("**/api/status", (r) =>
      r.fulfill({ status: 409, json: { error: "busy" } }),
    );
    await p.evaluate(() => (location.hash = "safety"));
    await p.waitForFunction(() =>
      document.querySelector("#body")?.innerText.includes("Station busy"),
    );
    assert.ok(
      !(await p.locator("#body").innerText()).includes("Controller fault"),
    );
    await p.unroute("**/api/status");
    assert.deepEqual(writes, []);
    await p.setViewportSize({ width: 1440, height: 940 });
    await p.goto(op + "/studio#calibration");
    await waitForBothViews();
    await p.evaluate(() => (location.hash = "desk"));

    await p.waitForFunction(
      () =>
        document.querySelector("#connection")?.textContent ===
        "Software fixture",
    );
    await p.waitForFunction(
      () =>
        document
          .querySelector("[data-meta=without]")
          ?.getAttribute("aria-pressed") === "true",
    );
    await p.getByRole("navigation").getByRole("link",{name:"Safety & recovery"}).click();
    await p.waitForFunction(()=>document.querySelector("#exp-desk-programming")?.title.includes("Already in Programming"));
    assert.ok(await p.locator("#exp-desk-controller").isDisabled());
    assert.ok(await p.locator("#exp-unlock").isDisabled());
    if(process.env.STUDIO_SCREENSHOTS){
      fs.mkdirSync(process.env.STUDIO_SCREENSHOTS,{recursive:true});await p.screenshot({path:process.env.STUDIO_SCREENSHOTS+"/studio-safety.png"});
    }
    const leaseCount=writes.filter(x=>x.endsWith("/page/open")).length;
    // Mock-only Desk transition exercises the actual command, state refresh and shared lease.
    p.once("dialog",d=>d.accept());
    const execReceipt=p.waitForResponse(r=>r.url().endsWith("/desk-operation")&&r.request().postDataJSON()?.action==="execution");
    await p.locator("#exp-desk-execution").click();
    assert.equal((await execReceipt).status(),200);
    await p.waitForFunction(()=>document.querySelector("#exp-desk-execution")?.disabled && document.querySelector("#exp-desk-execution").textContent.includes("active"));
    await p.getByRole("navigation").getByRole("link",{name:"Manual control"}).click();
    await p.waitForFunction(()=>document.querySelector("#studio-width-form button[type=submit]")?.disabled===false);
    assert.ok(!writes.some(x=>x.endsWith("/manual/action")));
    await p.locator("#studio-width").fill("3.2");
    const hand = p.waitForRequest(r=>r.url().endsWith("/manual/action"));
    await p.locator("#studio-width-form button[type=submit]").click();
    assert.equal((await hand).postDataJSON().arguments.position, 0.4);
    await p.waitForFunction(()=>document.querySelector("#manual-receipt")?.textContent.includes("command completed"));
    p.once("dialog",d=>d.accept());
    await p.locator("#switch-programming").click();
    await p.waitForFunction(()=>document.querySelector("#manual-mode")?.textContent==="Programming");
    assert.ok(await p.locator("#studio-width-form button[type=submit]").isDisabled());
    assert.match(await p.locator("#manual-hand-hint").innerText(),/Pilot/);
    assert.equal(writes.filter(x=>x.endsWith("/manual/action")).length,1);
    await p.getByRole("navigation").getByRole("link",{name:"Safety & recovery"}).click();
    p.once("dialog",d=>d.accept());
    await p.locator("#exp-desk-execution").click();
    await p.waitForFunction(()=>document.querySelector("#exp-desk-execution")?.textContent.includes("active"));
    assert.equal(writes.filter(x=>x.endsWith("/page/open")).length,leaseCount);
    await p.getByRole("navigation").getByRole("link",{name:"Experiment desk"}).click();
    assert.ok(!writes.some((x) => x.includes("experiment/start")));
    await p.locator("[data-draft=goal]").fill("Read fixture state");
    await p.locator("[data-draft=criteria]").fill("A state receipt exists");
    await p.locator("[data-review]").click();
    const start = p.getByRole("button", {
      name: "Start experiment",
      exact: true,
    });
    assert.ok(await start.isEnabled());
    p.on("dialog", (d) =>
      d.type() === "prompt"
        ? d.accept("Scene restored in software")
        : d.accept(),
    );
    const response = p.waitForResponse(
      (r) => r.url() === op + "/api/hardware/experiment/start",
    );
    await start.click();
    const receipt = await response;
    assert.equal(receipt.status(), 202, await receipt.text());
    await p.waitForFunction(
      () =>
        document.querySelector("[data-run-action=confirm-reset]") &&
        !document.querySelector("[data-run-action=confirm-reset]").disabled,
    );
    const reset = p.waitForResponse(
      (r) => r.url() === op + "/api/hardware/experiment/confirm-reset",
    );
    await p.locator("[data-run-action=confirm-reset]").click();
    assert.equal((await reset).status(), 202);
    await p.goto(op+'/hardware?lang=en#gripper-control');
    await p.locator('#studio-width-form').waitFor({state:'visible'});
    assert.equal(new URL(p.url()).pathname,'/studio');
    assert.equal(await p.locator('#studio-width-form button[type=submit]').innerText(),'Set');
    assert.equal(await p.locator('[data-hand-cm="0"]').innerText(),'Close');
    const shell=await p.evaluate(()=>{window.documentMarker=Math.random();return window.documentMarker;});
    for(const width of [1440,390,320]){
      await p.setViewportSize({width,height:900});
      for(const route of ['desk/evidence','safety','manual/position','hardware/poses','library/profiles','library/references','library/presets','tools/cap','tools/planning','tools/perception','tools/api','tools/diagnostics','history/records']){
        await p.evaluate(route=>location.hash=route,route);
        await p.waitForFunction(()=>document.querySelector('#station-widgets')?.dataset.route===location.hash.slice(1)&&!document.querySelector('#station-widgets').hidden);
        const text=await p.locator('body').innerText();
        assert.ok(!/[\u3400-\u9fff]/u.test(text),'Untranslated operator controls: '+route+' '+text.match(/.{0,50}[\u3400-\u9fff].{0,40}/u)?.[0]);
        assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'Overflow '+width+' '+route);
        assert.equal(await p.evaluate(()=>window.documentMarker),shell);
      }
    }
    await p.goto(op+'/hardware?lang=en#recovery-panel');
    await p.locator('#exp-desk-controller').waitFor({state:'visible'});
    assert.equal(new URL(p.url()).hash,'#safety');
    assert.deepEqual(errors, []);
    console.log(
      "PASS · four widths, nine rooms, English fixture, draft, trace, export, busy, server write denial, native Mock start and explicit reset.",
    );
  } finally {
    if (browser) await browser.close();
    child.stdin.end();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
