import fs from "node:fs";
import path from "node:path";
import ts from "typescript";

const MAX_FILE_BYTES = 1024 * 1024;
const ALLOWED = new Set([".ts", ".tsx", ".js", ".jsx"]);
const EXCLUDED = new Set(["node_modules", ".git", "dist", "build", "coverage", ".next"]);

function insideRoot(root, candidate) {
  const relative = path.relative(root, candidate);
  return relative === "" || (!relative.startsWith("..") && !path.isAbsolute(relative));
}

function readSource(root, candidate) {
  if (!insideRoot(root, candidate)) return null;
  let fd;
  try {
    fd = fs.openSync(candidate, fs.constants.O_RDONLY | (fs.constants.O_NOFOLLOW ?? 0));
    const stat = fs.fstatSync(fd);
    if (!stat.isFile() || stat.size > MAX_FILE_BYTES) return null;
    const chunks = [];
    let total = 0;
    const buffer = Buffer.alloc(64 * 1024);
    while (true) {
      const count = fs.readSync(fd, buffer, 0, buffer.length, null);
      if (count === 0) break;
      total += count;
      if (total > MAX_FILE_BYTES) return null;
      chunks.push(Buffer.from(buffer.subarray(0, count)));
    }
    return Buffer.concat(chunks).toString("utf8");
  } catch {
    return null;
  } finally {
    if (fd !== undefined) fs.closeSync(fd);
  }
}

function walk(root, current = root, output = []) {
  let entries;
  try {
    entries = fs.readdirSync(current, { withFileTypes: true });
  } catch {
    return output;
  }
  for (const entry of entries) {
    if (entry.isSymbolicLink()) continue;
    if (entry.isDirectory()) {
      if (!EXCLUDED.has(entry.name) && !entry.name.startsWith(".")) {
        walk(root, path.join(current, entry.name), output);
      }
      continue;
    }
    if (!entry.isFile() || !ALLOWED.has(path.extname(entry.name))) continue;
    output.push(path.join(current, entry.name));
  }
  return output;
}

const sensitiveName = /(?:access[_-]?token|refresh[_-]?token|auth(?:entication)?[_-]?token|jwt|password|passwd|secret|api[_-]?key|authorization)/i;
const tokenName = /(?:token|jwt|auth)/i;

export function analyzeSource(source, fileName = "source.tsx") {
  const scriptKind = /\.tsx$/i.test(fileName) ? ts.ScriptKind.TSX
    : /\.jsx$/i.test(fileName) ? ts.ScriptKind.JSX
    : /\.js$/i.test(fileName) ? ts.ScriptKind.JS : ts.ScriptKind.TS;
  const sourceFile = ts.createSourceFile(fileName, source, ts.ScriptTarget.Latest, true, scriptKind);
  if (sourceFile.parseDiagnostics.length) {
    return { findings: [], skipped: true, reason: "parse-error" };
  }
  const findings = [];
  const seen = new Set();
  const add = (ruleId, node, title, evidence, recommendation) => {
    const start = node.getStart(sourceFile);
    const key = ruleId + ":" + start;
    if (seen.has(key)) return;
    seen.add(key);
    const pos = sourceFile.getLineAndCharacterOfPosition(start);
    findings.push({
      rule_id: ruleId, title, severity: "review", confidence: "low",
      file: fileName, line: pos.line + 1, column: pos.character + 1,
      evidence, recommendation
    });
  };
  const propertyName = node => {
    if (ts.isPropertyAccessExpression(node)) return node.name.text;
    if (ts.isElementAccessExpression(node) && node.argumentExpression && ts.isStringLiteralLike(node.argumentExpression)) return node.argumentExpression.text;
    return "";
  };
  const isSensitiveLiteral = node => ts.isStringLiteralLike(node) && sensitiveName.test(node.text);
  const visit = node => {
    if (ts.isJsxAttribute(node) && node.name.getText(sourceFile) === "dangerouslySetInnerHTML") {
      add("RSE-FE-001", node, "JSX uses dangerouslySetInnerHTML",
        "A JSX property injects HTML into the rendered document.",
        "Trace the HTML source and require context-appropriate sanitization before rendering.");
    }
    if (ts.isBinaryExpression(node) && node.operatorToken.kind === ts.SyntaxKind.EqualsToken &&
        ts.isPropertyAccessExpression(node.left) && node.left.name.text === "innerHTML") {
      add("RSE-FE-001", node, "DOM innerHTML assignment",
        "A direct assignment writes a value to innerHTML.",
        "Prefer textContent or a vetted sanitizer and verify the input trust boundary.");
    }
    if (ts.isCallExpression(node)) {
      const callee = node.expression;
      if ((ts.isIdentifier(callee) && callee.text === "eval") ||
          (ts.isPropertyAccessExpression(callee) && callee.name.text === "eval")) {
        add("RSE-FE-003", node, "Dynamic eval execution",
          "The source invokes eval with a runtime expression.",
          "Remove dynamic evaluation or constrain the input to a non-executable data format.");
      }
      if (ts.isPropertyAccessExpression(callee) && callee.name.text === "setItem" &&
          ts.isPropertyAccessExpression(callee.expression) &&
          ["localStorage", "sessionStorage"].includes(callee.expression.name.text) &&
          node.arguments.length >= 2 && isSensitiveLiteral(node.arguments[0])) {
        add("RSE-FE-002", node, "Sensitive value stored in browser storage",
          "A token/credential-like storage key is written to localStorage or sessionStorage.",
          "Review XSS exposure and token lifetime; prefer appropriately configured HttpOnly cookies where suitable.");
      }
      if (ts.isPropertyAccessExpression(callee) && callee.name.text === "set" &&
          ts.isIdentifier(callee.expression) && callee.expression.text === "params" &&
          node.arguments.length >= 2 && isSensitiveLiteral(node.arguments[0])) {
        add("RSE-FE-004", node, "Sensitive credential added to URL parameters",
          "A credential-like key is added to URLSearchParams.",
          "Do not place credentials in URLs; use an authorization header or secure request body.");
      }
      if (ts.isPropertyAccessExpression(callee) && callee.expression.getText(sourceFile) === "console" &&
          node.arguments.some(arg => ts.isIdentifier(arg) && sensitiveName.test(arg.text))) {
        add("RSE-FE-005", node, "Potential credential or secret written to console",
          "A console call receives an identifier with a credential-like name.",
          "Redact sensitive values and avoid logging authentication material or personal data.");
      }
    }
    if (ts.isNewExpression(node) && ts.isIdentifier(node.expression) && node.expression.text === "Function") {
      add("RSE-FE-003", node, "Dynamic Function constructor",
        "The source constructs a function from runtime strings.",
        "Avoid dynamic code construction; use explicit, typed control flow.");
    }
    ts.forEachChild(node, visit);
  };
  visit(sourceFile);
  return { findings, skipped: false };
}

export function scanDirectory(targetRoot) {
  const root = fs.realpathSync(targetRoot);
  const findings = [];
  const skipped = [];
  for (const file of walk(root)) {
    const source = readSource(root, file);
    if (source === null) {
      skipped.push({ file: path.relative(root, file), reason: "unreadable-or-out-of-scope" });
      continue;
    }
    const result = analyzeSource(source, path.relative(root, file));
    if (result.skipped) {
      skipped.push({ file: path.relative(root, file), reason: result.reason });
      continue;
    }
    findings.push(...result.findings);
  }
  return { engine: "RSE-frontend", findings, skipped };
}
