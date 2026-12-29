import { expect, Page } from "@playwright/test";
import * as fs from "node:fs";

const SMTP_INBOX_FILE = process.env.E2E_SMTP_INBOX_FILE || "";

function countMessagesFor(email: string): number {
  if (!SMTP_INBOX_FILE || !fs.existsSync(SMTP_INBOX_FILE)) return 0;
  const target = email.trim().toLowerCase();
  return fs
    .readFileSync(SMTP_INBOX_FILE, "utf-8")
    .split(/\r?\n/)
    .filter((l) => l.trim().length > 0)
    .map((l) => JSON.parse(l) as { to: string })
    .filter((m) => m.to.toLowerCase().includes(target)).length;
}

export async function waitForNewEmailOtp(email: string, previousCount: number, timeoutMs = 15_000): Promise<string> {
  if (!SMTP_INBOX_FILE) {
    throw new Error("E2E_SMTP_INBOX_FILE must be set for isolated test email OTP verification.");
  }
  const target = email.trim().toLowerCase();
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    if (fs.existsSync(SMTP_INBOX_FILE)) {
      const matching = fs
        .readFileSync(SMTP_INBOX_FILE, "utf-8")
        .split(/\r?\n/)
        .filter((l) => l.trim().length > 0)
        .map((l) => JSON.parse(l) as { to: string; plain: string })
        .filter((m) => m.to.toLowerCase().includes(target));
      if (matching.length > previousCount) {
        const last = matching[matching.length - 1];
        const m = last.plain.match(/\b(\d{6})\b/);
        if (m) return m[1];
      }
    }
    await new Promise((r) => setTimeout(r, 150));
  }
  throw new Error(`Timed out waiting for test email OTP delivered to ${target}.`);
}

export async function fillSixDigitBoxes(page: Page, code: string): Promise<void> {
  for (let i = 0; i < 6; i += 1) {
    await page.getByLabel(`Digit ${i + 1} of 6`).fill(code[i]);
  }
}

export async function signInWithEmailOtp(
  page: Page,
  email: string,
  password: string,
  opts?: { totpCode?: string; expectMfaOnly?: boolean }
): Promise<void> {
  const beforeCount = countMessagesFor(email);
  await page.goto("/login", { waitUntil: "networkidle" });
  const emailInput = page.locator("#login-email");
  await expect(emailInput).toHaveCount(1, { timeout: 10_000 });
  await emailInput.fill(email);
  await page.locator("#login-password").fill(password);
  await page.getByRole("button", { name: /^Login$|Sign In to Console|SIGN IN|AUTHENTICATE/i }).click();

  await expect(page).toHaveURL(/\/login(?:\?.*)?$/, { timeout: 20_000 });
  await expect(page.getByRole("heading", { name: "Verify Your Email" })).toBeVisible({ timeout: 20_000 });

  const otp = await waitForNewEmailOtp(email, beforeCount);
  await fillSixDigitBoxes(page, otp);
  await page.getByRole("button", { name: /^Verify OTP$/i }).click();

  if (opts?.expectMfaOnly || opts?.totpCode) {
    await expect(page.getByRole("heading", { name: "Authenticator code" })).toBeVisible({ timeout: 15_000 });
    if (opts.expectMfaOnly && !opts.totpCode) {
      return;
    }
    await fillSixDigitBoxes(page, opts.totpCode!);
    await page.getByRole("button", { name: /Verify Authenticator Code/i }).click();
  }

  await expect(page).toHaveURL(/\/dashboard/, { timeout: 20_000 });
}
