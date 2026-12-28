import assert from "node:assert/strict";
import test from "node:test";
import { evaluatePasswordStrength } from "./passwordStrength";

test("empty and short passwords flagged as weak/too short", () => {
  assert.equal(evaluatePasswordStrength("").score, 0);
  assert.equal(evaluatePasswordStrength("Ab1!short").label, "Too short");
});

test("12-char strong password with 3+ classes passes checks", () => {
  const res = evaluatePasswordStrength("SafePass!123");
  assert.equal(res.checks.length12, true);
  assert.equal(res.checks.threeClassesOr16, true);
  assert.equal(res.checks.within72Bytes, true);
  assert.equal(res.score, 3);
});

test("16-char passphrase with 3+ classes scores very strong", () => {
  const res = evaluatePasswordStrength("EnterpriseVault#2026");
  assert.equal(res.score, 4);
  assert.equal(res.label, "Very strong");
});

test("passwords exceeding 72 UTF-8 bytes are flagged", () => {
  const res = evaluatePasswordStrength("A1!" + "x".repeat(75));
  assert.equal(res.checks.within72Bytes, false);
  assert.equal(res.score, 1);
});
