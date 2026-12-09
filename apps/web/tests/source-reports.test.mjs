import assert from "node:assert/strict";
import test from "node:test";
import { summarizeSource } from "../lib/source-checklist.ts";
import { compareSourceReports } from "../lib/source-comparison.ts";

const item = (file, line, symbol) => ({ code: "target_instance_method_missing", column: 4, file, line, symbol });

function report(findings, sha256, extra = {}) {
  return {
    input_evidence: { filename: "mod-source.zip", sha256 },
    target: { minecraft: "1.17.1", forge: "37.1.1", java: 16 },
    verification: { build: "not_run", game_test: "not_run" },
    source_analysis: { parsedFiles: 3, unparsedFiles: 0, findingCount: findings.length, findings, limitations: [] },
    ...extra,
  };
}

test("matches moved findings without losing duplicate counts", () => {
  const previous = report([item("A.java", 10, "Owner.missing"), item("A.java", 18, "Owner.missing")], "old");
  const revised = report([item("A.java", 30, "Owner.missing"), item("B.java", 8, "Other.missing")], "new");
  const result = compareSourceReports(previous, revised);
  assert.equal(result.carriedOver, 1);
  assert.equal(result.newFindings[0].file, "B.java");
  assert.equal(result.noLongerReported[0].line, 18);
  assert.equal(result.comparisonLimits, false);
});

test("preserves uncertainty, same ZIP evidence and compilation status", () => {
  const old = report([], "same", { compile_check: { status: "failed" } });
  const revised = report([], "same", { compile_check: { status: "passed" } });
  revised.source_analysis.unparsedFiles = 1;
  const result = compareSourceReports(old, revised);
  assert.equal(result.comparisonLimits, true);
  assert.equal(result.sameArchive, true);
  assert.equal(result.previousCompile, "failed");
  assert.equal(result.revisedCompile, "passed");
});

test("an exported checklist distinguishes Java compilation from an installable build", () => {
  const sample = report([item("Mod.java", 4, "Level.removed")], "sample", {
    official_release_lookup: { status: "found", versions: [{ number: "1.0.0", channel: "release", url: "https://modrinth.com/mod/example/version/example" }] },
    compile_check: { status: "passed", diagnostics: [], detail: "Compiled with Java 16" },
  });
  const text = summarizeSource(sample);
  assert.match(text, /Mod.java:4:4/);
  assert.match(text, /Modrinth target releases/);
  assert.match(text, /Java compile check: passed/);
  assert.match(text, /Installable build: not run/);
  assert.match(text, /Game test: not run/);
});

test("a built candidate still shows game testing as pending", () => {
  const sample = report([], "candidate", { verification: { build: "passed", game_test: "not_run" } });
  const text = summarizeSource(sample);
  assert.match(text, /Installable build: passed/);
  assert.match(text, /Game test: not run/);
});


test("the checklist identifies a recorded game test as owner-reported", () => {
  const sample = report([], "candidate", {
    verification: { build: "passed", game_test: "failed" },
    game_test_recorded_at: "2026-12-09T15:13:00Z",
  });
  const text = summarizeSource(sample);
  assert.match(text, /Installable build: passed/);
  assert.match(text, /Game test: failed/);
  assert.match(text, /Reported by the owner at 2026-12-09T15:13:00Z/);
});
