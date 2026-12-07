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
    await p.goto(op + "/studio");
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
    await p.waitForFunction(()=>document.documentElement.lang==='en');
    assert.equal(await p.locator('#manual-gripper').innerText(),'Set');
    assert.equal(await p.locator('[data-manual-width="0"]').innerText(),'Close');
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
