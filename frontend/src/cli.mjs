#!/usr/bin/env node
import { scanDirectory } from "./scanner.mjs";

const target = process.argv[2];
if (!target) {
  process.stderr.write("Usage: npm run scan -- <approved-source-directory>\n");
  process.exitCode = 2;
} else {
  try {
    const report = scanDirectory(target);
    process.stdout.write(JSON.stringify(report, null, 2) + "\n");
  } catch {
    process.stderr.write("Scan failed: target directory could not be safely opened.\n");
    process.exitCode = 2;
  }
}
