import test from "node:test";
import assert from "node:assert/strict";
import {
  applyOtpDigitInput,
  formatCountdown,
} from "./auth-challenge";

test("formatCountdown renders MM:SS and clamps negatives to 00:00", () => {
  assert.equal(formatCountdown(300), "05:00");
  assert.equal(formatCountdown(65), "01:05");
  assert.equal(formatCountdown(0), "00:00");
  assert.equal(formatCountdown(-12), "00:00");
});

test("applyOtpDigitInput accepts single digit and advances focus", () => {
  const res = applyOtpDigitInput(["", "", "", "", "", ""], 0, "4");
  assert.deepEqual(res.next, ["4", "", "", "", "", ""]);
  assert.equal(res.focusIndex, 1);
});

test("applyOtpDigitInput strips non-numeric characters", () => {
  const res = applyOtpDigitInput(["1", "", "", "", "", ""], 1, "abc!@#");
  assert.deepEqual(res.next, ["1", "", "", "", "", ""]);
  assert.equal(res.focusIndex, 1);
});

test("applyOtpDigitInput distributes pasted 6-digit code across all boxes", () => {
  const res = applyOtpDigitInput(["", "", "", "", "", ""], 0, "49 82-15x");
  assert.deepEqual(res.next, ["4", "9", "8", "2", "1", "5"]);
  assert.equal(res.focusIndex, 5);
});
