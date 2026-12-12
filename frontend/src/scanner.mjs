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


function isFunctionScope(node) {
  return ts.isFunctionDeclaration(node) || ts.isFunctionExpression(node) ||
    ts.isArrowFunction(node) || ts.isMethodDeclaration(node) ||
    ts.isConstructorDeclaration(node) || ts.isGetAccessorDeclaration(node) ||
    ts.isSetAccessorDeclaration(node);
}

function propertyPath(node) {
  if (ts.isIdentifier(node)) return node.text;
  if (ts.isPropertyAccessExpression(node)) {
    const prefix = propertyPath(node.expression);
    return prefix ? prefix + "." + node.name.text : "";
  }
  if (ts.isElementAccessExpression(node) && node.argumentExpression &&
      ts.isStringLiteralLike(node.argumentExpression)) {
    const prefix = propertyPath(node.expression);
    return prefix ? prefix + "." + node.argumentExpression.text : "";
  }
  return "";
}

function unwrapExpression(node) {
  let current = node;
  while (current && (ts.isParenthesizedExpression(current) ||
      ts.isAsExpression(current) || ts.isTypeAssertionExpression(current) ||
      ts.isNonNullExpression(current) || ts.isSatisfiesExpression(current))) {
    current = current.expression;
  }
  return current;
}

function isRecognizedHtmlSanitizer(node) {
  const expression = unwrapExpression(node);
  return Boolean(expression && ts.isCallExpression(expression) &&
    ts.isPropertyAccessExpression(expression.expression) &&
    expression.expression.expression.getText() === "DOMPurify" &&
    expression.expression.name.text === "sanitize" &&
    expression.arguments.length >= 1);
}

function isConstDeclaration(node) {
  return ts.isVariableDeclaration(node) &&
    ts.isIdentifier(node.name) &&
    node.parent && ts.isVariableDeclarationList(node.parent) &&
    (node.parent.flags & ts.NodeFlags.Const) !== 0;
}

function sanitizedHtmlNames(nodes) {
  const safeNames = new Set();
  let changed = true;
  while (changed) {
    changed = false;
    for (const node of nodes) {
      if (!isConstDeclaration(node) || !node.initializer || safeNames.has(node.name.text)) continue;
      const initializer = unwrapExpression(node.initializer);
      if (isRecognizedHtmlSanitizer(initializer) ||
          (ts.isIdentifier(initializer) && safeNames.has(initializer.text))) {
        safeNames.add(node.name.text);
        changed = true;
      }
    }
  }
  return safeNames;
}

function isSanitizedHtmlValue(node, safeNames) {
  const expression = unwrapExpression(node);
  if (!expression) return false;
  if (ts.isJsxExpression(expression) && expression.expression) {
    return isSanitizedHtmlValue(expression.expression, safeNames);
  }
  if (isRecognizedHtmlSanitizer(expression)) return true;
  if (ts.isIdentifier(expression) && safeNames.has(expression.text)) return true;
  if (ts.isObjectLiteralExpression(expression)) {
    const htmlProperty = expression.properties.find(property =>
      ts.isPropertyAssignment(property) &&
      (property.name.getText() === "__html" ||
       (ts.isStringLiteralLike(property.name) && property.name.text === "__html")));
    return Boolean(htmlProperty && isSanitizedHtmlValue(htmlProperty.initializer, safeNames));
  }
  return false;
}

function isTaintedExpression(node, taintedNames) {
  if (ts.isIdentifier(node) && taintedNames.has(node.text)) return true;
  const pathValue = propertyPath(node);
  if (new Set([
    "location.search", "location.href", "window.location.search",
    "window.location.href", "request.url", "request.query",
    "req.url", "req.query"
  ]).has(pathValue)) return true;
  if (pathValue.endsWith(".target.value")) return true;
  let tainted = false;
  ts.forEachChild(node, child => {
    if (!tainted && isTaintedExpression(child, taintedNames)) tainted = true;
  });
  return tainted;
}

function walkScope(node, scope, callback) {
  callback(node);
  ts.forEachChild(node, child => {
    if (child !== scope && isFunctionScope(child)) return;
    walkScope(child, scope, callback);
  });
}

function collectFunctionScopes(node, scopes) {
  ts.forEachChild(node, child => {
    if (isFunctionScope(child)) scopes.push(child);
    collectFunctionScopes(child, scopes);
  });
}

function analyzeTaintedFlows(sourceFile, add) {
  const scopes = [sourceFile];
  collectFunctionScopes(sourceFile, scopes);
  for (const scope of scopes) {
    const nodes = [];
    walkScope(scope, scope, node => nodes.push(node));
    const taintedNames = new Set();
    const safeHtmlNames = sanitizedHtmlNames(nodes);
    let changed = true;
    while (changed) {
      changed = false;
      for (const node of nodes) {
        if (ts.isVariableDeclaration(node) && ts.isIdentifier(node.name) &&
            node.initializer && isTaintedExpression(node.initializer, taintedNames) &&
            !taintedNames.has(node.name.text)) {
          taintedNames.add(node.name.text);
          changed = true;
        }
        if (ts.isBinaryExpression(node) &&
            node.operatorToken.kind === ts.SyntaxKind.EqualsToken &&
            ts.isIdentifier(node.left) &&
            isTaintedExpression(node.right, taintedNames) &&
            !taintedNames.has(node.left.text)) {
          taintedNames.add(node.left.text);
          changed = true;
        }
      }
    }

    for (const node of nodes) {
      let sinkExpression = null;
      let sinkTitle = "";
      if (ts.isBinaryExpression(node) &&
          node.operatorToken.kind === ts.SyntaxKind.EqualsToken &&
          ts.isPropertyAccessExpression(node.left) &&
          node.left.name.text === "innerHTML") {
        sinkExpression = node.right;
        sinkTitle = "User-controlled data may reach innerHTML";
      } else if (ts.isJsxAttribute(node) &&
          node.name.getText(sourceFile) === "dangerouslySetInnerHTML") {
        sinkExpression = node.initializer;
        sinkTitle = "User-controlled data may reach dangerouslySetInnerHTML";
      } else if (ts.isCallExpression(node)) {
        const callee = node.expression;
        if ((ts.isIdentifier(callee) && callee.text === "eval") ||
            (ts.isPropertyAccessExpression(callee) && callee.name.text === "eval")) {
          sinkExpression = node.arguments[0] ?? null;
          sinkTitle = "User-controlled data may reach eval";
        } else if (ts.isPropertyAccessExpression(callee) &&
            callee.name.text === "setItem" &&
            ts.isIdentifier(callee.expression) &&
            ["localStorage", "sessionStorage"].includes(callee.expression.text) &&
            node.arguments.length >= 2 &&
            ts.isStringLiteralLike(node.arguments[0]) &&
            sensitiveName.test(node.arguments[0].text)) {
          sinkExpression = node.arguments[1];
          sinkTitle = "User-controlled data may reach credential-like browser storage";
        } else if (ts.isPropertyAccessExpression(callee) &&
            callee.name.text === "set" &&
            ts.isIdentifier(callee.expression) &&
            callee.expression.text === "params" &&
            node.arguments.length >= 2 &&
            ts.isStringLiteralLike(node.arguments[0]) &&
            sensitiveName.test(node.arguments[0].text)) {
          sinkExpression = node.arguments[1];
          sinkTitle = "User-controlled data may reach a sensitive URL parameter";
        }
      } else if (ts.isNewExpression(node) &&
          ts.isIdentifier(node.expression) &&
          node.expression.text === "Function") {
        sinkExpression = node.arguments?.[node.arguments.length - 1] ?? null;
        sinkTitle = "User-controlled data may reach the Function constructor";
      }
      const htmlSink = sinkTitle.includes("innerHTML") || sinkTitle.includes("dangerouslySetInnerHTML");
      if (sinkExpression && !(htmlSink && isSanitizedHtmlValue(sinkExpression, safeHtmlNames)) &&
          isTaintedExpression(sinkExpression, taintedNames)) {
        add(
          "RSE-FE-006", sinkExpression, sinkTitle,
          "A source-like browser/request value reaches a security-sensitive sink through local variable assignments.",
          "Trace the full data path and validate or contextually encode the value before the sink. Sanitizer behavior is not inferred by this prototype."
        );
      }
    }
  }
}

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
          ts.isIdentifier(callee.expression) &&
          ["localStorage", "sessionStorage"].includes(callee.expression.text) &&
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
  analyzeTaintedFlows(sourceFile, add);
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
