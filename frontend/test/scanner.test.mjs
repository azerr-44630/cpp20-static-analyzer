import test from "node:test";
import assert from "node:assert/strict";
import { analyzeSource } from "../src/scanner.mjs";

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
