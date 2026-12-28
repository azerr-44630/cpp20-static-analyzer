import fs from "node:fs";
import path from "node:path";
import ts from "typescript";

const MAX_FILE_BYTES = 1024 * 1024;
const MAX_FILES = 5000;
const MAX_TOTAL_BYTES = 50 * 1024 * 1024;
const MAX_DEPTH = 32;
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
    return new TextDecoder("utf-8", { fatal: true }).decode(Buffer.concat(chunks));
  } catch {
    return null;
  } finally {
    if (fd !== undefined) fs.closeSync(fd);
  }
}

function walk(root, current = root, output = [], depth = 0) {
  if (depth > MAX_DEPTH) {
    output.depthLimitReached = true;
    return output;
  }
  let entries;
  try {
    entries = fs.readdirSync(current, { withFileTypes: true });
  } catch {
    return output;
  }
  for (const entry of entries) {
    if (output.fileLimitReached) return output;
    if (entry.isSymbolicLink()) continue;
    if (entry.isDirectory()) {
      if (!EXCLUDED.has(entry.name) && !entry.name.startsWith(".")) {
        walk(root, path.join(current, entry.name), output, depth + 1);
      }
      continue;
    }
    if (!entry.isFile() || !ALLOWED.has(path.extname(entry.name))) continue;
    if (output.length >= MAX_FILES) {
      output.fileLimitReached = true;
      return output;
    }
    output.push(path.join(current, entry.name));
  }
  return output;
}

function resolveSafeRoot(targetRoot) {
  const absolute = path.resolve(targetRoot);
  const parsed = path.parse(absolute);
  let current = parsed.root;
  const parts = absolute.slice(parsed.root.length).split(path.sep).filter(Boolean);
  for (const part of parts) {
    current = path.join(current, part);
    const metadata = fs.lstatSync(current);
    if (metadata.isSymbolicLink()) {
      throw new Error("Target root and its parent path must not contain symlinks.");
    }
  }
  if (!fs.statSync(absolute).isDirectory()) {
    throw new Error("Target root must be a directory.");
  }
  return fs.realpathSync(absolute);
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

function isTaintedExpression(node, taintedNames, summaries = new Map()) {
  if (!node) return false;
  if (ts.isIdentifier(node) && taintedNames.has(node.text)) return true;
  if (ts.isCallExpression(node) && ts.isIdentifier(node.expression)) {
    const summary = summaries.get(node.expression.text);
    if (summary) {
      return node.arguments.some((argument, index) =>
        summary.returnParameters.has(index) && isTaintedExpression(argument, taintedNames, summaries));
    }
    if (summaries.ambiguousNames?.has(node.expression.text)) return false;
  }
  const pathValue = propertyPath(node);
  if (new Set(["location.search", "location.href", "window.location.search", "window.location.href",
    "request.url", "request.query", "req.url", "req.query"]).has(pathValue)) return true;
  if (pathValue.endsWith(".target.value")) return true;
  let tainted = false;
  ts.forEachChild(node, child => {
    if (!tainted && isTaintedExpression(child, taintedNames, summaries)) tainted = true;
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

function collectScopeTaint(nodes, initialNames, summaries) {
  const taintedNames = new Set(initialNames);
  let changed = true;
  let rounds = 0;
  while (changed && rounds < 64) {
    changed = false;
    rounds += 1;
    for (const node of nodes) {
      if (ts.isVariableDeclaration(node) && ts.isIdentifier(node.name) && node.initializer &&
          isTaintedExpression(node.initializer, taintedNames, summaries) && !taintedNames.has(node.name.text)) {
        taintedNames.add(node.name.text); changed = true;
      }
      if (ts.isBinaryExpression(node) && node.operatorToken.kind === ts.SyntaxKind.EqualsToken &&
          ts.isIdentifier(node.left) && isTaintedExpression(node.right, taintedNames, summaries) &&
          !taintedNames.has(node.left.text)) {
        taintedNames.add(node.left.text); changed = true;
      }
    }
  }
  return taintedNames;
}

function buildFunctionSummaries(sourceFile) {
  const declarations = [];
  const nameCounts = new Map();
  const collect = node => {
    if (ts.isFunctionDeclaration(node) && node.name) {
      declarations.push(node);
      nameCounts.set(node.name.text, (nameCounts.get(node.name.text) ?? 0) + 1);
    }
    ts.forEachChild(node, collect);
  };
  collect(sourceFile);
  const unique = declarations.filter(node => nameCounts.get(node.name.text) === 1 && node.parameters.length <= 8);
  const uniqueByName = new Map(unique.map(declaration => [declaration.name.text, declaration]));
  const callGraph = new Map();

  for (const declaration of unique) {
    const nodes = [];
    walkScope(declaration, declaration, node => nodes.push(node));
    const calls = new Set();
    for (const node of nodes) {
      if (ts.isCallExpression(node) && ts.isIdentifier(node.expression) &&
          uniqueByName.has(node.expression.text)) {
        calls.add(node.expression.text);
      }
    }
    callGraph.set(declaration.name.text, calls);
  }

  // Exclude direct and mutual recursion, plus wrappers that depend on a
  // recursive summary. This keeps bounded summaries from inventing a
  // parameter-to-return path through an unresolved recursive call graph.
  const unsupportedNames = new Set();
  const visited = new Set();
  const active = [];
  const visit = name => {
    const cycleStart = active.indexOf(name);
    if (cycleStart >= 0) {
      for (const member of active.slice(cycleStart)) unsupportedNames.add(member);
      return;
    }
    if (visited.has(name)) return;
    active.push(name);
    for (const target of callGraph.get(name) ?? []) visit(target);
    active.pop();
    visited.add(name);
  };
  for (const name of callGraph.keys()) visit(name);

  let propagated = true;
  while (propagated) {
    propagated = false;
    for (const [name, calls] of callGraph) {
      if (!unsupportedNames.has(name) && [...calls].some(target => unsupportedNames.has(target))) {
        unsupportedNames.add(name);
        propagated = true;
      }
    }
  }

  const supported = unique.filter(declaration => !unsupportedNames.has(declaration.name.text));
  const summaries = new Map();
  for (const declaration of supported) {
    summaries.set(declaration.name.text, { declaration, returnParameters: new Set() });
  }

  let changed = true, rounds = 0;
  while (changed && rounds < 8) {
    changed = false; rounds += 1;
    for (const declaration of supported) {
      const summary = summaries.get(declaration.name.text);
      const nodes = [];
      walkScope(declaration, declaration, node => nodes.push(node));
      for (let index = 0; index < declaration.parameters.length; index += 1) {
        const parameter = declaration.parameters[index];
        if (!ts.isIdentifier(parameter.name) || summary.returnParameters.has(index)) continue;
        const names = collectScopeTaint(nodes, [parameter.name.text], summaries);
        if (nodes.some(node => ts.isReturnStatement(node) && node.expression &&
            isTaintedExpression(node.expression, names, summaries))) {
          summary.returnParameters.add(index); changed = true;
        }
      }
    }
  }
  summaries.ambiguousNames = new Set([
    ...[...nameCounts.entries()].filter(([, count]) => count > 1).map(([name]) => name),
    ...unsupportedNames,
  ]);
  return summaries;
}

function analyzeTaintedFlows(sourceFile, add) {
  const scopes = [sourceFile];
  collectFunctionScopes(sourceFile, scopes);
  const summaries = buildFunctionSummaries(sourceFile);
  const parameterSeeds = new Map();
  for (const summary of summaries.values()) parameterSeeds.set(summary.declaration, new Set());

  let changed = true, rounds = 0;
  while (changed && rounds < 8) {
    changed = false; rounds += 1;
    for (const scope of scopes) {
      const nodes = [];
      walkScope(scope, scope, node => nodes.push(node));
      const seed = scope !== sourceFile && parameterSeeds.has(scope)
        ? [...parameterSeeds.get(scope)].map(index => {
            const p = scope.parameters[index]; return p && ts.isIdentifier(p.name) ? p.name.text : null;
          }).filter(Boolean) : [];
      const names = collectScopeTaint(nodes, seed, summaries);
      for (const node of nodes) {
        if (!ts.isCallExpression(node) || !ts.isIdentifier(node.expression)) continue;
        const target = summaries.get(node.expression.text);
        if (!target) continue;
        const targetSeeds = parameterSeeds.get(target.declaration);
        for (let index = 0; index < Math.min(node.arguments.length, target.declaration.parameters.length); index += 1) {
          const p = target.declaration.parameters[index];
          if (!ts.isIdentifier(p.name) || !isTaintedExpression(node.arguments[index], names, summaries) ||
              targetSeeds.has(index)) continue;
          targetSeeds.add(index); changed = true;
        }
      }
    }
  }

  for (const scope of scopes) {
    const nodes = [];
    walkScope(scope, scope, node => nodes.push(node));
    const initialNames = scope !== sourceFile && parameterSeeds.has(scope)
      ? [...parameterSeeds.get(scope)].map(index => {
          const p = scope.parameters[index]; return p && ts.isIdentifier(p.name) ? p.name.text : null;
        }).filter(Boolean) : [];
    const taintedNames = collectScopeTaint(nodes, initialNames, summaries);
    const safeHtmlNames = sanitizedHtmlNames(nodes);

    for (const node of nodes) {
      let sinkExpression = null, sinkTitle = "";
      if (ts.isBinaryExpression(node) && node.operatorToken.kind === ts.SyntaxKind.EqualsToken &&
          ts.isPropertyAccessExpression(node.left) && node.left.name.text === "innerHTML") {
        sinkExpression = node.right; sinkTitle = "User-controlled data may reach innerHTML";
      } else if (ts.isJsxAttribute(node) && node.name.getText(sourceFile) === "dangerouslySetInnerHTML") {
        sinkExpression = node.initializer; sinkTitle = "User-controlled data may reach dangerouslySetInnerHTML";
      } else if (ts.isCallExpression(node)) {
        const callee = node.expression;
        if ((ts.isIdentifier(callee) && callee.text === "eval") ||
            (ts.isPropertyAccessExpression(callee) && callee.name.text === "eval")) {
          sinkExpression = node.arguments[0] ?? null; sinkTitle = "User-controlled data may reach eval";
        } else if (ts.isPropertyAccessExpression(callee) && callee.name.text === "setItem" &&
            ts.isIdentifier(callee.expression) && ["localStorage", "sessionStorage"].includes(callee.expression.text) &&
            node.arguments.length >= 2 && ts.isStringLiteralLike(node.arguments[0]) && sensitiveName.test(node.arguments[0].text)) {
          sinkExpression = node.arguments[1]; sinkTitle = "User-controlled data may reach credential-like browser storage";
        } else if (ts.isPropertyAccessExpression(callee) && callee.name.text === "set" &&
            ts.isIdentifier(callee.expression) && callee.expression.text === "params" &&
            node.arguments.length >= 2 && ts.isStringLiteralLike(node.arguments[0]) && sensitiveName.test(node.arguments[0].text)) {
          sinkExpression = node.arguments[1]; sinkTitle = "User-controlled data may reach a sensitive URL parameter";
        }
      } else if (ts.isNewExpression(node) && ts.isIdentifier(node.expression) && node.expression.text === "Function") {
        sinkExpression = node.arguments?.[node.arguments.length - 1] ?? null;
        sinkTitle = "User-controlled data may reach the Function constructor";
      }
      const htmlSink = sinkTitle.includes("innerHTML") || sinkTitle.includes("dangerouslySetInnerHTML");
      if (sinkExpression && !(htmlSink && isSanitizedHtmlValue(sinkExpression, safeHtmlNames)) &&
          isTaintedExpression(sinkExpression, taintedNames, summaries)) {
        add("RSE-FE-006", sinkExpression, sinkTitle,
          "A source-like browser/request value reaches a security-sensitive sink through local assignments or a bounded local function call.",
          "Trace the full data path and validate or contextually encode the value before the sink. Function summaries cover only uniquely named local declarations and simple parameter/return flows.");
      }
    }
  }
}

export function analyzeSource(source, fileName = "source.tsx") {
  if (typeof source !== "string" || Buffer.byteLength(source, "utf8") > MAX_FILE_BYTES) {
    return { findings: [], skipped: true, reason: "size-limit" };
  }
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
  const root = resolveSafeRoot(targetRoot);
  const files = walk(root);
  const findings = [];
  const skipped = [];
  let totalBytes = 0;
  for (const file of files) {
    const source = readSource(root, file);
    const relative = path.relative(root, file);
    if (source === null) {
      skipped.push({ file: relative, reason: "unreadable-or-out-of-scope" });
      continue;
    }
    const byteLength = Buffer.byteLength(source, "utf8");
    if (totalBytes + byteLength > MAX_TOTAL_BYTES) {
      skipped.push({ file: relative, reason: "aggregate-size-limit" });
      break;
    }
    totalBytes += byteLength;
    const result = analyzeSource(source, relative);
    if (result.skipped) {
      skipped.push({ file: relative, reason: result.reason });
      continue;
    }
    findings.push(...result.findings);
  }
  if (files.fileLimitReached) skipped.push({ file: "*", reason: "file-count-limit" });
  if (files.depthLimitReached) skipped.push({ file: "*", reason: "directory-depth-limit" });
  return { engine: "RSE-frontend", findings, skipped };
}
