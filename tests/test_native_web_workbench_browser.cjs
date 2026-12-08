"use strict";

// Native Windows DOM acceptance. No mocked API or mocked learning engine.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const net = require("node:net");
const { spawn } = require("node:child_process");
const { chromium } = require("playwright");

const ROOT = path.resolve(__dirname, "..");
const BINARY = process.env.CPPAPPLAB_TEST_BINARY;
const PYTHON = process.env.CPPAPPLAB_TEST_PYTHON || "python.exe";
const LAUNCHER = process.env.CPPAPPLAB_TEST_LAUNCHER;
const ARTIFACTS = process.env.CPPAPPLAB_BROWSER_ARTIFACT_DIR;
const HELLO = '#include <iostream>\nint main(){std::cout<<"Hello, CppAppLab!\\n";}\n';
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));

async function freePort() {
  const server = net.createServer();
  await new Promise((resolve, reject) => {
    server.once("error", reject);
    server.listen(0, "127.0.0.1", resolve);
  });
  const port = server.address().port;
  await new Promise((resolve, reject) => server.close(error => error ? reject(error) : resolve()));
  return port;
}

async function action(page, selector, expected) {
  const group = page.locator("#editor-actions-group");
  if (!(await group.evaluate(el => el.open))) await group.locator("summary").click();
  await page.locator(selector).click();
  await page.waitForFunction(value =>
    document.querySelector("#check-result")?.textContent.trim() === value,
    expected, { timeout: 45000 });
}


const R1_TASKS = [
  ["w1.hello-world", 1], ["w1.calculator", 9], ["w2.todo-cli", 19],
  ["w3.task-manager", 31], ["w4.quality-gate", 41], ["w5.system-lab", 31],
  ["w6.thread-pool", 34], ["w7.tcp-echo", 32], ["w7.tcp-chat", 37],
  ["w8.http-protocol", 33], ["w8.http-parser", 39], ["w8.static-files", 31],
  ["w8.router", 43], ["w8.http-server", 34], ["w8.http-connection-policy", 14],
  ["w8.http-keep-alive", 8], ["w8.http-connection-guards", 9],
  ["w8.http-graceful-shutdown", 5], ["w8.http-observability", 8],
  ["w8.http-operational-load", 5], ["w9.http-chunked", 35],
  ["w9.request-target", 39], ["w9.static-root", 34],
  ["w9.http-hardening", 24], ["w9.http-fuzzing", 21],
];
const R1_GATES = ["W5", "W6", "W7_ECHO", "W7_CHAT", "W8_FOUNDATION", "W9"];

async function candidateDom(page) {
  assert.ok(LAUNCHER, "R1 DOM requires extracted root EXE");
  const pkg = path.dirname(LAUNCHER);
  const catalog = fs.readFileSync(path.join(pkg, "course/tasks.tsv"), "utf8").split(/\r?\n/);
  assert.equal(R1_TASKS.reduce((n, entry) => n + entry[1], 0), 617);
  assert.match(await page.locator("#progress-summary").innerText(), /0 \/ 25/);
  assert.equal(await page.locator('.task-link[data-state="LINUX/WSL2 REQUIRED"]').count(), 0);

  async function api(route, method = "GET", body) {
    const response = await page.evaluate(async ({route, method, body}) => {
      const {csrf_token} = await (await fetch("/api/v1/session")).json();
      const result = await fetch(route, {
        method, headers: {"Content-Type": "application/json", "X-CppAppLab-Token": csrf_token},
        ...(body === undefined ? {} : {body: JSON.stringify(body)})
      });
      return {status: result.status, value: await result.json()};
    }, {route, method, body});
    assert.equal(response.status, 200, JSON.stringify(response));
    return response.value;
  }
  async function open(id) {
    await page.locator('.task-link[data-task-id="' + id + '"]').click();
    await page.waitForFunction(id =>
      document.querySelector("#task-breadcrumb")?.textContent === id, id);
    // A restored workspace can already be ready with Start hidden.
    await page.waitForFunction(() => {
      const start = document.querySelector("#start-button");
      const ready = document.querySelector("#workspace-state")?.textContent === "工作区已就绪" &&
        document.querySelector("#editor-engine-status")?.textContent === "基础编辑器（离线）";
      return ready || (start && !start.hidden && !start.disabled && start.getClientRects().length > 0);
    });
    if (await page.locator("#start-button").isVisible()) {
      await page.locator("#start-button").click();
    }
    await page.waitForFunction(() =>
      document.querySelector("#workspace-state")?.textContent === "工作区已就绪" &&
      document.querySelector("#editor-engine-status")?.textContent === "基础编辑器（离线）",
      null, {timeout: 30000});
  }

  for (const [index, [id, count]] of R1_TASKS.entries()) {
    const card = page.locator('.task-link[data-task-id="' + id + '"]');
    await page.waitForFunction(id =>
      document.querySelector('.task-link[data-task-id="' + id + '"]')?.dataset.state === "AVAILABLE", id);
    await open(id);
    const detail = await api("/api/v1/tasks/" + id);
    // exact_stdout has no gtest fixtures (catalog count 0), but its
    // real CLI check still records the single frozen output contract.
    if (id === "w1.hello-world") {
      assert.equal(detail.acceptance_kind, "exact_stdout", id);
      assert.equal(detail.expected_test_count, 0, id);
      assert.equal(count, 1, id);
    } else {
      assert.equal(detail.acceptance_kind, "cmake_gtest", id);
      assert.equal(detail.expected_test_count, count, id);
    }
    const row = catalog.find(line => line.startsWith(id + "\t")).split("\t");
    let reference = path.join(pkg, path.dirname(row[6]), "reference");
    if (id === "w8.http-operational-load") reference = path.join(pkg, "labs/w8/http-load-probe/reference");
    if (id === "w8.http-connection-policy") reference = path.join(pkg, "labs/w8/router/reference");
    if (["w8.http-keep-alive", "w8.http-connection-guards", "w8.http-graceful-shutdown",
         "w8.http-observability"].includes(id)) reference = path.join(pkg, "labs/w8/http-server/reference");
    const endpoint = "/api/v1/workspaces/" + id;
    // Test-only reference input through the real save API. Do not inject state,
    // evidence or results; the browser below starts the actual fixed check.
    for (const relative of detail.source_files) {
      let source = path.join(reference, relative);
      if (id === "w4.quality-gate" && relative === "tests/task_manager_test.cpp")
        source = path.join(reference, "src/task_manager_test.cpp");
      if (id === "w5.system-lab" && relative.startsWith("include/"))
        source = path.join(pkg, "course/fixtures/w5/system-lab", relative);
      if (["w5.system-lab", "w6.thread-pool"].includes(id) && relative.startsWith("tests/"))
        source = path.join(reference, "src", path.basename(relative));
      const content = id === "w1.hello-world" ? HELLO : fs.readFileSync(source, "utf8");
      assert.ok((await api(endpoint + "/files/" + relative, "PUT", {content})).saved, id + ": " + relative);
    }
    // Reload after external test-input seeding so the editor never contains a
    // stale starter buffer that could overwrite the reference on Check.
    await page.reload({waitUntil: "domcontentloaded"});
    await page.waitForFunction(() => document.querySelectorAll("#course-list .task-link").length === 25);
    await open(id);
    const checked = page.waitForResponse(response =>
      response.url().endsWith(endpoint + "/check") && response.request().method() === "POST",
      {timeout: 180000});
    const group = page.locator("#editor-actions-group");
    if (!(await group.evaluate(el => el.open))) await group.locator("summary").click();
    await page.locator("#check-button").click();
    const response = await checked;
    assert.equal(response.status(), 200, id);
    const result = await response.json();
    assert.ok(result.passed && result.summary.includes("Acceptance: " + count + "/" + count),
      id + ": " + JSON.stringify(result));
    await page.waitForFunction(() =>
      document.querySelector("#check-result")?.textContent.trim() === "PASS", null, {timeout: 30000});
    await page.waitForFunction(id =>
      document.querySelector('.task-link[data-task-id="' + id + '"]')?.dataset.state === "PASSED", id);
    assert.equal(await card.getAttribute("data-state"), "PASSED");
    if (index + 1 < R1_TASKS.length) {
      await page.waitForFunction(id =>
        document.querySelector('.task-link[data-task-id="' + id + '"]')?.dataset.state === "AVAILABLE",
        R1_TASKS[index + 1][0]);
    }
    await page.screenshot({path: path.join(ARTIFACTS, "r1-" + id + ".png")});
    console.log("PASS: R1 candidate DOM " + id + " " + count + "/" + count + ", actual check and next-course unlock.");
  }
  assert.match(await page.locator("#progress-summary").innerText(), /25 \/ 25/);
  await page.reload({waitUntil: "domcontentloaded"});
  await page.waitForFunction(() =>
    document.querySelectorAll('.task-link[data-state="PASSED"]').length === 25);
  console.log("PASS: R1 extracted root EXE browser 25/25, 617/617; actual DOM checks, reload and progression. Reference inputs seeded by real save API.");
}

async function main(candidate = false) {
  assert.equal(process.platform, "win32");
  assert.ok(BINARY && fs.existsSync(BINARY), "Real native cppapplab.exe required");
  assert.ok(ARTIFACTS, "Screenshot artifact directory required");
  fs.mkdirSync(ARTIFACTS, { recursive: true });
  const base = fs.mkdtempSync(path.join(os.tmpdir(), "cppapplab-native-dom-"));
  const home = path.join(base, "学员 资料");
  fs.mkdirSync(home);
  const port = await freePort();
  const url = "http://127.0.0.1:" + port;
  const childEnv = { ...process.env, USERPROFILE: home, CPPAPPLAB_STATE_DIR: path.join(base, "学习记录"),
    CPPAPPLAB_NATIVE_BUILD_ROOT: path.join(base, "cache") };
  for (const gate of R1_GATES) {
    delete childEnv['CPPAPPLAB_NATIVE_R1_' + gate + '_CANDIDATE'];
    if (candidate) childEnv['CPPAPPLAB_NATIVE_R1_' + gate + '_CANDIDATE'] = '1';
  }
  if (LAUNCHER) {
    assert.ok(fs.existsSync(LAUNCHER), "Extracted native root EXE required");
    for (const key of Object.keys(childEnv)) {
      if (key.toUpperCase() === "PATH") delete childEnv[key];
    }
    childEnv.PATH = [path.join(process.env.SystemRoot, "System32"), process.env.SystemRoot].join(path.delimiter);
    childEnv.CPPAPPLAB_NO_PAUSE = "1";
  }
  const child = spawn(LAUNCHER || PYTHON, LAUNCHER ?
    ["--no-browser", "--port", String(port)] : [
      path.join(ROOT, "web", "server", "cppapplab_web.py"),
      "--root", ROOT, "--cppapplab", BINARY, "--host", "127.0.0.1", "--port", String(port)
    ], {
    cwd: LAUNCHER ? base : ROOT, windowsHide: true, stdio: ["ignore", "pipe", "pipe"],
    env: childEnv
  });
  let logs = "", browser;
  let startupError;
  child.on("error", error => { startupError = error; });
  for (const stream of [child.stdout, child.stderr]) {
    stream.setEncoding("utf8");
    stream.on("data", chunk => { logs += chunk; });
  }
  try {
    let ready = false;
    for (let index = 0; index < 150; ++index) {
      if (startupError) throw startupError;
      if (child.exitCode !== null) throw new Error("Native service exited early");
      try {
        const health = await (await fetch(url + "/api/v1/health")).json();
        if (health.status === "ok" && health.execution_environment === "native-windows") {
          ready = true;
          break;
        }
      } catch {}
      await sleep(200);
    }
    assert.ok(ready, "Native service did not become ready");
    browser = await chromium.launch({ headless: true });
    const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    // Force the existing offline editor branch, not a synthetic replacement.
    await page.route("**/vs/loader.js", route => route.abort());
    await page.goto(url, { waitUntil: "domcontentloaded" });
    await page.waitForFunction(() =>
      document.querySelectorAll("#course-list .task-link").length === 25 &&
      document.querySelector("#execution-environment")?.textContent.includes("Windows 原生"));
    if (candidate) {
      await candidateDom(page);
      assert.deepEqual(errors, []);
      return;
    }
    assert.match(await page.locator("#progress-summary").innerText(), /0 \/ 25/);
    assert.equal(await page.locator('.task-link[data-state="LINUX/WSL2 REQUIRED"]').count(), 0);
    await page.locator('.task-link[data-task-id="w5.system-lab"]').click();
    await page.waitForFunction(() =>
      document.querySelector("#task-breadcrumb")?.textContent === "w5.system-lab");
    const lockedBeforePrerequisite = await page.evaluate(async () => {
      const { csrf_token } = await (await fetch("/api/v1/session")).json();
      const response = await fetch("/api/v1/tasks/w5.system-lab/start", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CppAppLab-Token": csrf_token },
        body: "{}"
      });
      return { status: response.status, body: await response.json() };
    });
    // Native Windows execution is available, but pedagogical progression is
    // still enforced: W5 cannot start until W4 has a current passing result.
    assert.equal(lockedBeforePrerequisite.status, 409, lockedBeforePrerequisite);
    assert.match(JSON.stringify(lockedBeforePrerequisite.body), /w4\.quality-gate|locked/i);
    assert.equal(await page.locator("#build-button").isDisabled(), true);
    assert.equal(await page.locator("#run-button").isDisabled(), true);
    assert.equal(await page.locator("#check-button").isDisabled(), true);
    const rejected = await page.evaluate(async () => {
      const { csrf_token } = await (await fetch("/api/v1/session")).json();
      const headers = { "Content-Type": "application/json", "X-CppAppLab-Token": csrf_token };
      const attempt = async (path, body) => (await fetch(path, {
        method: "POST", headers, body: JSON.stringify(body)
      })).status;
      return [
        await attempt("/api/v1/tasks/w5.system-lab/handoff", { command: "anything" }),
        await attempt("/api/v1/tasks/w1.hello-world/handoff", {})
      ];
    });
    assert.deepEqual(rejected, [400, 409]);
    await page.screenshot({ path: path.join(ARTIFACTS, "windows-native-25-default.png") });

    await page.locator('.task-link[data-task-id="w1.hello-world"]').click();
    await page.waitForFunction(() =>
      document.querySelector("#task-breadcrumb")?.textContent === "w1.hello-world");
    await page.locator("#start-button").click();
    await page.waitForFunction(() =>
      document.querySelector("#workspace-state")?.textContent === "工作区已就绪" &&
      document.querySelector("#editor-engine-status")?.textContent === "基础编辑器（离线）",
      null, { timeout: 20000 });
    await page.locator("#source-editor").fill(HELLO);
    await page.waitForFunction(() =>
      document.querySelector("#save-state")?.textContent === "已保存到本地工作区",
      null, { timeout: 10000 });
    await action(page, "#build-button", "构建成功");
    await action(page, "#run-button", "执行成功");
    assert.match(await page.locator("#console-output").textContent(), /Hello, CppAppLab!/);
    await action(page, "#check-button", "PASS");
    await page.waitForFunction(() =>
      document.querySelector('.task-link[data-task-id="w1.calculator"]')?.dataset.state === "AVAILABLE");
    await page.screenshot({ path: path.join(ARTIFACTS, "windows-native-w1-pass.png") });
    await page.locator("#task-details summary").click();
    const downloadPromise = page.waitForEvent("download");
    await page.locator("#source-export").click();
    const downloaded = await downloadPromise;
    assert.equal(downloaded.suggestedFilename(), "CppAppLab-Windows-sources.json");
    const exchange = JSON.parse(fs.readFileSync(await downloaded.path(), "utf8"));
    assert.deepEqual(exchange.tasks.map(task => task.task_id), ["w1.hello-world"]);
    assert.equal(exchange.tasks[0].files[0].content, HELLO);
    assert.deepEqual(Object.keys(exchange.tasks[0]).sort(), ["files", "task_id"]);
    await page.screenshot({ path: path.join(ARTIFACTS, "windows-source-export.png") });
    assert.deepEqual(errors, []);
    console.log("PASS: " + (LAUNCHER ? "extracted root EXE" : "native Windows") + " browser, environment distinction, offline editor, real W1 build/run/check and calculator unlock.");
  } catch (error) {
    console.error(logs);
    throw error;
  } finally {
    if (browser) await browser.close();
    if (child.exitCode === null && child.pid) {
      const exited = new Promise(resolve => child.once("exit", resolve));
      child.kill();
      await Promise.race([exited, sleep(10000)]);
    }
    fs.rmSync(base, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 });
  }
}
(async () => {
  await main();
  if (process.env.CPPAPPLAB_CI_NATIVE_R1_BROWSER === "1") await main(true);
})().catch(error => { console.error(error.stack || error); process.exitCode = 1; });
