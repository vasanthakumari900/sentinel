import { describe, it } from "node:test";
import assert from "node:assert/strict";
import {
  formatApiErrorDetail,
  formatLocalDateTime,
  isJwtExpiredUxOnly,
  parseUtcTimestamp,
  sanitizeCallbackUrl,
} from "./clientHelpers";

function makeUnsignedJwt(payload: Record<string, unknown>): string {
  const encode = (obj: Record<string, unknown>) =>
    Buffer.from(JSON.stringify(obj)).toString("base64url");
  return `${encode({ alg: "HS256", typ: "JWT" })}.${encode(payload)}.sig`;
}

describe("clientHelpers", () => {
  it("formats string and FastAPI validation array details cleanly", () => {
    assert.equal(formatApiErrorDetail({ detail: "Invalid credentials" }), "Invalid credentials");
    assert.equal(
      formatApiErrorDetail({
        detail: [
          { loc: ["body", "email"], msg: "field required" },
          { loc: ["body", "password"], msg: "too short" },
        ],
      }),
      "email: field required; password: too short"
    );
    assert.equal(formatApiErrorDetail(null, "Fallback"), "Fallback");
    assert.equal(formatApiErrorDetail({ detail: [] }, "Fallback"), "Fallback");
  });

  it("sanitizes callbackUrl against open redirects and login loops", () => {
    assert.equal(sanitizeCallbackUrl("/screening/CASE-1"), "/screening/CASE-1");
    assert.equal(sanitizeCallbackUrl("/history?risk=SUSPICIOUS"), "/history?risk=SUSPICIOUS");
    assert.equal(sanitizeCallbackUrl("https://evil.example"), "/dashboard");
    assert.equal(sanitizeCallbackUrl("//evil.example"), "/dashboard");
    assert.equal(sanitizeCallbackUrl("/\\evil.example"), "/dashboard");
    assert.equal(sanitizeCallbackUrl("/login"), "/dashboard");
    assert.equal(sanitizeCallbackUrl("/login?callbackUrl=/x"), "/dashboard");
    assert.equal(sanitizeCallbackUrl(null), "/dashboard");
  });

  it("detects expired JWT exp for UX redirect avoidance only", () => {
    const now = 1_700_000_000_000;
    const expired = makeUnsignedJwt({ exp: Math.floor(now / 1000) - 10 });
    const valid = makeUnsignedJwt({ exp: Math.floor(now / 1000) + 600 });
    const noExp = makeUnsignedJwt({ sub: "user-1" });

    assert.equal(isJwtExpiredUxOnly(expired, now), true);
    assert.equal(isJwtExpiredUxOnly(valid, now), false);
    assert.equal(isJwtExpiredUxOnly(noExp, now), false);
    assert.equal(isJwtExpiredUxOnly("", now), true);
    assert.equal(isJwtExpiredUxOnly("not-a-jwt", now), false);
  });

  it("parses naive UTC timestamps from SQLite as UTC rather than local time", () => {
    const naive = parseUtcTimestamp("2026-12-17T03:13:41.029942");
    const explicit = parseUtcTimestamp("2026-12-17T03:13:41.029942Z");
    assert.ok(naive && explicit);
    assert.equal(naive.toISOString(), explicit.toISOString());
    assert.equal(parseUtcTimestamp("invalid"), null);
    assert.equal(formatLocalDateTime(null, "N/A"), "N/A");
    assert.ok(formatLocalDateTime("2026-12-17 03:13:41").length > 0);
  });
});
