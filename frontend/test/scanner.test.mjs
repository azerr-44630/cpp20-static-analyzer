import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { analyzeSource, scanDirectory } from "../src/scanner.mjs";

test("detects dangerous JSX HTML injection", () => {
  const result = analyzeSource('const view = <div dangerouslySetInnerHTML={{ __html: html }} />;', "view.tsx");
  assert.deepEqual(result.findings.map(x => x.rule_id), ["RSE-FE-001"]);
});

test("detects direct innerHTML assignment", () => {
  const result = analyzeSource('element.innerHTML = untrusted;', "view.ts");
  assert.deepEqual(result.findings.map(x => x.rule_id), ["RSE-FE-001"]);
});

test("detects credential-like browser storage", () => {
  const result = analyzeSource('localStorage.setItem("access_token", token);', "auth.ts");
  assert.deepEqual(result.findings.map(x => x.rule_id), ["RSE-FE-002"]);
});

test("detects eval and Function constructor", () => {
  const result = analyzeSource('eval(input); const f = new Function("x", input);', "code.ts");
  assert.deepEqual(result.findings.map(x => x.rule_id), ["RSE-FE-003", "RSE-FE-003"]);
});

test("detects sensitive URL parameter and console logging", () => {
  const result = analyzeSource('params.set("access_token", token); console.log(password);', "auth.ts");
  assert.deepEqual(result.findings.map(x => x.rule_id), ["RSE-FE-004", "RSE-FE-005"]);
});

test("does not flag ordinary storage, text, or sanitized JSX", () => {
  const source = 'localStorage.setItem("theme", "dark"); const x = <p>{message}</p>; element.textContent = message;';
  assert.deepEqual(analyzeSource(source, "view.tsx").findings, []);
});

test("does not flag comments and strings that resemble dangerous code", () => {
  const source = '// eval(input)\nconst example = "localStorage.setItem(\\\"token\\\", value)";';
  assert.deepEqual(analyzeSource(source, "example.ts").findings, []);
});

test("reports malformed source as skipped without throwing", () => {
  const result = analyzeSource('const = <div>', "broken.tsx");
  assert.equal(result.skipped, true);
  assert.equal(result.reason, "parse-error");
});

test("does not follow source-file symlinks", () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "rse-fe-"));
  const outside = path.join(os.tmpdir(), "rse-fe-outside.ts");
  try {
    fs.writeFileSync(outside, 'localStorage.setItem("access_token", token);');
    fs.symlinkSync(outside, path.join(root, "linked.ts"));
    const report = scanDirectory(root);
    assert.deepEqual(report.findings, []);
    assert.deepEqual(report.skipped, []);
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
    fs.rmSync(outside, { force: true });
  }
});

test("skips files larger than the configured read limit", () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "rse-fe-"));
  try {
    fs.writeFileSync(path.join(root, "large.ts"), " ".repeat(1024 * 1024 + 1));
    const report = scanDirectory(root);
    assert.deepEqual(report.findings, []);
    assert.deepEqual(report.skipped, [{ file: "large.ts", reason: "unreadable-or-out-of-scope" }]);
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});


test("tracks browser input through local aliases into innerHTML", () => {
  const source = [
    "function render(event) {",
    "  const raw = event.target.value;",
    "  const alias = raw;",
    "  element.innerHTML = alias;",
    "}"
  ].join("\n");
  const result = analyzeSource(source, "view.ts");
  assert.deepEqual(result.findings.map(x => x.rule_id).sort(), ["RSE-FE-001", "RSE-FE-006"]);
});

test("tracks location search into eval within the same function", () => {
  const source = [
    "function run() {",
    "  const query = location.search;",
    "  const next = query;",
    "  eval(next);",
    "}"
  ].join("\n");
  const result = analyzeSource(source, "router.ts");
  assert.deepEqual(result.findings.map(x => x.rule_id).sort(), ["RSE-FE-003", "RSE-FE-006"]);
});

test("does not leak taint between separate function scopes", () => {
  const source = [
    "function first() { const raw = location.search; }",
    "function second() { element.innerHTML = raw; }"
  ].join("\n");
  const result = analyzeSource(source, "scopes.ts");
  assert.deepEqual(result.findings.map(x => x.rule_id), ["RSE-FE-001"]);
});

test("tracks URLSearchParams input into a credential-like storage value", () => {
  const source = [
    "function save() {",
    "  const params = new URLSearchParams(location.search);",
    "  const value = params.get('access_token');",
    "  localStorage.setItem('access_token', value);",
    "}"
  ].join("\n");
  const result = analyzeSource(source, "auth.ts");
  assert.deepEqual(result.findings.map(x => x.rule_id).sort(), ["RSE-FE-002", "RSE-FE-006"]);
});


test("recognizes DOMPurify.sanitize directly at an innerHTML sink", () => {
  const source = [
    "function render() {",
    "  const raw = location.search;",
    "  element.innerHTML = DOMPurify.sanitize(raw);",
    "}"
  ].join(String.fromCharCode(10));
  const result = analyzeSource(source, "sanitized.ts");
  assert.deepEqual(result.findings.map(x => x.rule_id), ["RSE-FE-001"]);
});

test("tracks const aliases of DOMPurify-sanitized HTML values", () => {
  const source = [
    "function render() {",
    "  const raw = location.search;",
    "  const clean = DOMPurify.sanitize(raw);",
    "  const safeAlias = clean;",
    "  element.innerHTML = safeAlias;",
    "}"
  ].join(String.fromCharCode(10));
  const result = analyzeSource(source, "sanitized-alias.ts");
  assert.deepEqual(result.findings.map(x => x.rule_id), ["RSE-FE-001"]);
});

test("recognizes sanitized __html values in JSX without suppressing the HTML review rule", () => {
  const source = [
    "function render() {",
    "  const raw = location.search;",
    "  const clean = DOMPurify.sanitize(raw);",
    "  return <div dangerouslySetInnerHTML={{ __html: clean }} />;",
    "}"
  ].join(String.fromCharCode(10));
  const result = analyzeSource(source, "sanitized.tsx");
  assert.deepEqual(result.findings.map(x => x.rule_id), ["RSE-FE-001"]);
});

test("does not trust arbitrary functions named sanitize", () => {
  const source = [
    "function render() {",
    "  const raw = location.search;",
    "  const clean = sanitize(raw);",
    "  element.innerHTML = clean;",
    "}"
  ].join(String.fromCharCode(10));
  const result = analyzeSource(source, "unknown-sanitizer.ts");
  assert.deepEqual(result.findings.map(x => x.rule_id).sort(), ["RSE-FE-001", "RSE-FE-006"]);
});

test("HTML sanitizer recognition does not suppress taint at dynamic-code sinks", () => {
  const source = [
    "function run() {",
    "  const raw = location.search;",
    "  const clean = DOMPurify.sanitize(raw);",
    "  eval(clean);",
    "}"
  ].join(String.fromCharCode(10));
  const result = analyzeSource(source, "wrong-context.ts");
  assert.deepEqual(result.findings.map(x => x.rule_id).sort(), ["RSE-FE-003", "RSE-FE-006"]);
});


test("tracks tainted arguments into a local function HTML sink", () => {
  const source = [
    "function render(value) { element.innerHTML = value; }",
    "function handle() { const raw = location.search; render(raw); }"
  ].join("\n");
  const result = analyzeSource(source, "calls.ts");
  assert.deepEqual(result.findings.map(x => x.rule_id).sort(), ["RSE-FE-001", "RSE-FE-006"]);
});

test("tracks tainted values returned from a local function into eval", () => {
  const source = [
    "function identity(value) { return value; }",
    "function run() { const raw = location.search; const next = identity(raw); eval(next); }"
  ].join("\n");
  const result = analyzeSource(source, "returns.ts");
  assert.deepEqual(result.findings.map(x => x.rule_id).sort(), ["RSE-FE-003", "RSE-FE-006"]);
});

test("tracks taint through a two-function call chain", () => {
  const source = [
    "function identity(value) { return value; }",
    "function forward(input) { const next = identity(input); return next; }",
    "function run() { const raw = location.search; const result = forward(raw); element.innerHTML = result; }"
  ].join("\n");
  const result = analyzeSource(source, "chain.ts");
  assert.deepEqual(result.findings.map(x => x.rule_id).sort(), ["RSE-FE-001", "RSE-FE-006"]);
});

test("does not report an uncalled function parameter as tainted", () => {
  const source = "function render(value) { element.innerHTML = value; }";
  const result = analyzeSource(source, "unreached.ts");
  assert.deepEqual(result.findings.map(x => x.rule_id), ["RSE-FE-001"]);
});

test("does not infer flows through unrelated functions", () => {
  const source = [
    "function clean(value) { return 'fixed'; }",
    "function run() { const raw = location.search; const result = clean(raw); eval(result); }"
  ].join("\n");
  const result = analyzeSource(source, "negative.ts");
  assert.deepEqual(result.findings.map(x => x.rule_id), ["RSE-FE-003"]);
});

test("does not merge ambiguous duplicate function names into a summary", () => {
  const source = [
    "function forward(value) { return value; }",
    "function forward(value) { return 'safe'; }",
    "function run() { const raw = location.search; eval(forward(raw)); }"
  ].join("\n");
  const result = analyzeSource(source, "ambiguous.ts");
  assert.deepEqual(result.findings.map(x => x.rule_id), ["RSE-FE-003"]);
});


test("does not infer return-taint summaries through direct recursion", () => {
  const source = [
    "function recurse(value) { return recurse(value); }",
    "function run() { const raw = location.search; eval(recurse(raw)); }"
  ].join("\n");
  const result = analyzeSource(source, "recursive.ts");
  assert.deepEqual(result.findings.map(x => x.rule_id), ["RSE-FE-003"]);
});

test("does not infer return-taint through mutual recursion or wrappers that depend on it", () => {
  const source = [
    "function first(value) { return second(value); }",
    "function second(value) { return first(value); }",
    "function wrapper(value) { return first(value); }",
    "function run() { const raw = location.search; eval(wrapper(raw)); }"
  ].join("\n");
  const result = analyzeSource(source, "mutual-recursion.ts");
  assert.deepEqual(result.findings.map(x => x.rule_id), ["RSE-FE-003"]);
});


test("rejects a symlink as the scan root", () => {
  const target = fs.mkdtempSync(path.join(os.tmpdir(), "rse-fe-target-"));
  const parent = fs.mkdtempSync(path.join(os.tmpdir(), "rse-fe-parent-"));
  const link = path.join(parent, "linked-root");
  try {
    fs.symlinkSync(target, link, "dir");
    assert.throws(() => scanDirectory(link));
  } catch (error) {
    if (error.code !== "EPERM" && error.code !== "EACCES" && error.code !== "ENOTSUP") throw error;
  } finally {
    fs.rmSync(parent, { recursive: true, force: true });
    fs.rmSync(target, { recursive: true, force: true });
  }
});

test("skips source files that are not valid UTF-8", () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "rse-fe-"));
  try {
    fs.writeFileSync(path.join(root, "invalid.ts"), Buffer.from([0xff, 0xfe, 0xfd]));
    const report = scanDirectory(root);
    assert.deepEqual(report.findings, []);
    assert.deepEqual(report.skipped, [{ file: "invalid.ts", reason: "unreadable-or-out-of-scope" }]);
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test("bounds direct source analysis input size", () => {
  const result = analyzeSource(" ".repeat(1024 * 1024 + 1), "large.ts");
  assert.equal(result.skipped, true);
  assert.equal(result.reason, "size-limit");
});

test("bounds recursive directory traversal depth", () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "rse-fe-"));
  try {
    let nested = root;
    for (let index = 0; index < 35; index += 1) {
      nested = path.join(nested, "d");
      fs.mkdirSync(nested);
    }
    fs.writeFileSync(path.join(nested, "deep.ts"), "const value = 1;");
    const report = scanDirectory(root);
    assert.ok(report.skipped.some(item => item.reason === "directory-depth-limit"));
    assert.deepEqual(report.findings, []);
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});
