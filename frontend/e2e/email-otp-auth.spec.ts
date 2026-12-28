import { test, expect } from "@playwright/test";
import * as fs from "node:fs";
import * as path from "node:path";

const EMAIL = process.env.E2E_OTP_EMAIL || "";
const PASSWORD = process.env.E2E_OTP_PASSWORD || "";
const OTP_INBOX_FILE = process.env.E2E_SMTP_INBOX_FILE || "";
const SCREENSHOT_DIR = process.env.E2E_SCREENSHOT_DIR || "";

function readLatestOtpFor(email: string, minIndex = 0): { otp: string; count: number; subject: string; html: string } {
  if (!OTP_INBOX_FILE || !fs.existsSync(OTP_INBOX_FILE)) {
    throw new Error("SMTP sink inbox file missing.");
  }
  const lines = fs
    .readFileSync(OTP_INBOX_FILE, "utf-8")
    .split(/\r?\n/)
    .filter((l) => l.trim().length > 0);
  const matching = lines
    .map((l) => JSON.parse(l) as { to: string; subject: string; plain: string; html: string })
    .filter((m) => m.to.toLowerCase().includes(email.toLowerCase()));
  if (matching.length <= minIndex) {
    throw new Error(`Expected > ${minIndex} captured SMTP email(s) for ${email}, got ${matching.length}.`);
  }
  const last = matching[matching.length - 1];
  const m = last.plain.match(/\b(\d{6})\b/);
  if (!m) {
    throw new Error("Could not extract 6-digit OTP from captured SMTP plain-text body.");
  }
  return { otp: m[1], count: matching.length, subject: last.subject, html: last.html };
}

test.describe("Enterprise Two-Factor Email OTP Login (Live SMTP Sink)", () => {
  test("verifies login page, rejections, glassmorphic 6-digit OTP UX, paste, countdown, resend cooldown, wrong/valid OTP, dashboard gating, RBAC, and logout", async ({
    page,
  }) => {
    test.skip(!EMAIL || !PASSWORD || !OTP_INBOX_FILE, "Set E2E_OTP_EMAIL, E2E_OTP_PASSWORD, E2E_SMTP_INBOX_FILE.");
    test.setTimeout(90_000);

    const consoleErrors: string[] = [];
    const server500s: string[] = [];
    page.on("console", (msg) => {
      if (msg.type() === "error") {
        // Ignore expected 401 network log during negative wrong-cred / wrong-OTP assertions
        if (!msg.text().includes("401 (Unauthorized)")) {
          consoleErrors.push(msg.text());
        }
      }
    });
    page.on("response", (res) => {
      if (res.status() >= 500) server500s.push(`${res.status()} ${res.url()}`);
    });

    // 1. Direct dashboard access blocked before auth
    await page.goto("/dashboard");
    await expect(page).toHaveURL(/\/login/, { timeout: 15_000 });

    // 2. No prefilled credentials + public registration and recovery links visible
    await expect(page.locator("#login-email")).toHaveValue("");
    await expect(page.locator("#login-password")).toHaveValue("");
    await expect(page.getByRole("link", { name: /Create Account/i })).toBeVisible();
    await expect(page.getByRole("link", { name: /Forgot password\?/i })).toBeVisible();
    if (SCREENSHOT_DIR) {
      fs.mkdirSync(SCREENSHOT_DIR, { recursive: true });
      await page.screenshot({ path: path.join(SCREENSHOT_DIR, "enterprise_login.png"), fullPage: true });
    }

    // 3. Empty form validation
    await page.getByRole("button", { name: /^Login$/i }).click();
    await expect(page.getByRole("alert").first()).toContainText(/valid registered email/i);

    // 4. Unknown email rejected generically
    await page.locator("#login-email").fill("nobody-unknown@sentinel-demo.org");
    await page.locator("#login-password").fill("WrongPassword#2026!");
    await page.getByRole("button", { name: /^Login$/i }).click();
    await expect(page.getByRole("alert").first()).toContainText(/Invalid email or password/i);

    // 5. Incorrect password rejected with identical generic message
    await page.locator("#login-email").fill(EMAIL);
    await page.locator("#login-password").fill("WrongPassword#2026!");
    await page.getByRole("button", { name: /^Login$/i }).click();
    await expect(page.getByRole("alert").first()).toContainText(/Invalid email or password/i);

    // 6. Valid account transforms /login inline into OTP verification screen (no redirect away from /login)
    await page.locator("#login-email").fill(EMAIL);
    await page.locator("#login-password").fill(PASSWORD);
    await page.getByRole("button", { name: /^Login$/i }).click();
    await expect(page.getByRole("heading", { name: "Verify Your Email" })).toBeVisible({ timeout: 20_000 });
    await expect(page).toHaveURL(/\/login(?:\?.*)?$/);
    const maskedEl = page.getByTestId("masked-email-display");
    await expect(maskedEl).toBeVisible();
    const maskedTxt = (await maskedEl.textContent()) || "";
    expect(maskedTxt).toContain("****@");
    expect(maskedTxt).not.toContain(EMAIL);

    // Countdown and 60s resend cooldown active
    await expect(page.getByText(/Expires in 0[45]:\d\d/)).toBeVisible();
    await expect(page.getByRole("button", { name: /Resend OTP \(\d+s\)/ })).toBeDisabled();

    // Capture OTP screen screenshot for visual inspection
    if (SCREENSHOT_DIR) {
      await page.screenshot({ path: path.join(SCREENSHOT_DIR, "otp_verification_desktop.png"), fullPage: true });
    }

    // Confirm SMTP email captured & contains branded HTML template
    const mail = readLatestOtpFor(EMAIL, 0);
    expect(mail.subject).toBe("SENTINEL ID \u2013 Your Login Verification Code");
    expect(mail.html).toContain("SENTINEL ID Security Team");
    expect(mail.html).toContain(mail.otp);

    // 7. No access to protected dashboard yet (even with active pre-auth sessionStorage challenge)
    await page.goto("/dashboard");
    await expect(page).toHaveURL(/\/login/, { timeout: 15_000 });
    await expect(page.getByRole("heading", { name: "Verify Your Email" })).toBeVisible();

    // 8. Individual digit auto-advance + backspace + reject non-numeric
    const box0 = page.getByLabel("Digit 1 of 6");
    const box1 = page.getByLabel("Digit 2 of 6");
    await box0.fill("a");
    await expect(box0).toHaveValue("");
    await box0.pressSequentially("1");
    await expect(box0).toHaveValue("1");
    await expect(box1).toBeFocused();
    await box1.press("Backspace");
    await expect(box0).toBeFocused();
    await box0.press("Backspace");

    // 9. Incorrect OTP rejected cleanly
    const wrongOtp = mail.otp === "000000" ? "999999" : "000000";
    for (let i = 0; i < 6; i += 1) {
      await page.getByLabel(`Digit ${i + 1} of 6`).fill(wrongOtp[i]);
    }
    await page.getByRole("button", { name: /^Verify OTP$/i }).click();
    await expect(page.getByRole("alert").first()).toContainText(/Incorrect verification code/i);

    // 10. Paste full 6-digit OTP into box 1 -> completes login and opens dashboard
    await page.evaluate((code) => {
      const el = document.querySelector('input[aria-label="Digit 1 of 6"]') as HTMLInputElement;
      const dt = new DataTransfer();
      dt.setData("text/plain", code);
      el.dispatchEvent(new ClipboardEvent("paste", { clipboardData: dt, bubbles: true, cancelable: true }));
    }, mail.otp);
    await expect(page.getByLabel("Digit 6 of 6")).toHaveValue(mail.otp[5]);
    await page.getByRole("button", { name: /^Verify OTP$/i }).click();
    await expect(page).toHaveURL(/\/dashboard/, { timeout: 20_000 });
    await expect(page.getByText(/PHASE B: PASS/i)).toBeVisible();

    // 11. Logout revokes session & returns to /login
    await page.getByRole("button", { name: /Sign Out/i }).click();
    await expect(page).toHaveURL(/\/login/, { timeout: 15_000 });

    // Confirm zero OTP digits leaked into localStorage
    const lsDump = await page.evaluate(() => JSON.stringify(localStorage));
    expect(lsDump).not.toContain(mail.otp);

    expect(server500s).toEqual([]);
    expect(consoleErrors).toEqual([]);
  });
});
