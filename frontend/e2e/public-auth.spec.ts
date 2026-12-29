import { test, expect } from "@playwright/test";
import * as fs from "node:fs";
import { fillSixDigitBoxes, waitForNewEmailOtp } from "./helpers/otpAuth";

const INBOX_FILE = process.env.E2E_SMTP_INBOX_FILE || "";
const SHOT_DIR = process.env.E2E_SCREENSHOT_DIR || "";

function countInboxFor(email: string): number {
  if (!INBOX_FILE || !fs.existsSync(INBOX_FILE)) return 0;
  const target = email.toLowerCase();
  return fs
    .readFileSync(INBOX_FILE, "utf-8")
    .split(/\r?\n/)
    .filter((l) => l.trim().length > 0)
    .map((l) => JSON.parse(l) as { to: string })
    .filter((m) => m.to.toLowerCase().includes(target)).length;
}

test.describe("Public Customer Registration, Inline Login OTP & Recovery", () => {
  test("registers directly to /login with zero OTP, performs inline OTP verification on /login, logs out, and requires fresh OTP on subsequent login", async ({
    page,
  }) => {
    test.skip(!INBOX_FILE, "Set E2E_SMTP_INBOX_FILE to an isolated loopback SMTP sink JSONL file.");
    const consoleErrors: string[] = [];
    page.on("console", (msg) => {
      if (msg.type() === "error") {
        // Ignore expected 400/401 network logs during duplicate-signup, wrong-OTP, and wrong-password assertions
        if (!msg.text().includes("401 (Unauthorized)") && !msg.text().includes("400 (Bad Request)")) {
          consoleErrors.push(msg.text());
        }
      }
    });

    // 1. Login page has zero role selection and shows Login, Forgot password, and Create Account
    await page.goto("/login");
    await expect(page.getByText(/ADMINISTRATOR|VERIFICATION_OFFICER|INVESTIGATOR/)).toHaveCount(0);
    await expect(page.getByRole("button", { name: /^Login$/i })).toBeVisible();
    await expect(page.getByRole("link", { name: /Forgot password\?/i })).toBeVisible();
    await expect(page.getByRole("link", { name: /Create Account/i })).toBeVisible();

    // 2. Navigate to /register and check logo, fields, strength indicator, and zero role selector
    await page.getByRole("link", { name: /Create Account/i }).click();
    await expect(page).toHaveURL(/\/register$/);
    await expect(page.getByText(/ADMINISTRATOR|VERIFICATION_OFFICER|INVESTIGATOR/)).toHaveCount(0);

    const regLogo = page.locator('img[alt="SENTINEL ID Logo"]').first();
    await expect(regLogo).toBeVisible();
    const regLogoInfo = await regLogo.evaluate((el: HTMLImageElement) => ({
      complete: el.complete,
      naturalWidth: el.naturalWidth,
      naturalHeight: el.naturalHeight,
    }));
    expect(regLogoInfo.complete && regLogoInfo.naturalWidth > 0).toBe(true);
    expect(regLogoInfo.naturalWidth).toBe(regLogoInfo.naturalHeight);

    const tag = Date.now().toString(36);
    const email = `public.e2e.${tag}@sentinel-demo.org`;
    const pw = `CustE2E!${tag}9#`;
    await page.getByLabel(/Full Name/i).fill("Aarav Customer");
    await page.getByLabel(/Email Address/i).fill(email);
    await page.getByLabel(/^Password$/i).fill(pw);
    await expect(page.getByTestId("password-strength-indicator")).toBeVisible();
    await page.getByLabel(/^Confirm Password$/i).fill(pw);

    if (SHOT_DIR) {
      await page.screenshot({ path: `${SHOT_DIR}/public_register_desktop.png`, fullPage: true });
    }

    await page.getByRole("button", { name: /Create Account/i }).click();

    // 3. Redirects directly to /login?registered=1 with exact success banner and ZERO OTP sent
    await expect(page).toHaveURL(/\/login\?registered=1$/, { timeout: 15_000 });
    await page.waitForLoadState("networkidle");
    await expect(page.getByRole("status").filter({ hasText: "Registration successful." })).toContainText(
      "Registration successful. Please log in using your registered email address and password."
    );
    await expect(page.getByRole("heading", { name: /Verify Your Email/i })).toHaveCount(0);
    await page.waitForTimeout(400);
    expect(countInboxFor(email)).toBe(0);

    // 3b. Duplicate registration rejected with explicit message + link to Login
    await page.goto("/register");
    await page.getByLabel(/Full Name/i).fill("Duplicate Attempt");
    await page.getByLabel(/Email Address/i).fill(email);
    await page.getByLabel(/^Password$/i).fill(pw);
    await page.getByLabel(/^Confirm Password$/i).fill(pw);
    await page.getByRole("button", { name: /Create Account/i }).click();
    await expect(page.getByRole("alert").first()).toContainText(
      "This email address is already registered. Please sign in instead."
    );
    await expect(page.getByRole("alert").getByRole("link", { name: /Go to Login/i })).toBeVisible();
    await page.getByRole("alert").getByRole("link", { name: /Go to Login/i }).click();
    await expect(page).toHaveURL(/\/login$/);

    // Dashboard must NOT be accessible after registration
    await page.goto("/dashboard");
    await expect(page).toHaveURL(/\/login/, { timeout: 15_000 });
    await page.waitForLoadState("networkidle");
    await expect(page.locator("#login-email")).toHaveCount(1, { timeout: 10_000 });

    // 4. Wrong password rejected with "Invalid email or password." and sends ZERO OTP
    await page.locator("#login-email").fill(email);
    await page.locator("#login-password").fill("WrongPassword#2026!");
    await page.getByRole("button", { name: /^Login$/i }).click();
    await expect(page.getByRole("alert").first()).toContainText(/Invalid email or password/i);
    await expect(page.getByRole("alert").first()).not.toContainText(/already registered|complete registration/i);
    await page.waitForTimeout(300);
    expect(countInboxFor(email)).toBe(0);

    // 5. Valid credentials transform /login INLINE into Verify Your Email screen (no /login/verify redirect)
    await page.locator("#login-email").fill(email);
    await page.locator("#login-password").fill(pw);
    await page.getByRole("button", { name: /^Login$/i }).click();
    await expect(page.getByRole("heading", { name: "Verify Your Email" })).toBeVisible({ timeout: 15_000 });
    await expect(page).toHaveURL(/\/login(?:\?.*)?$/);
    await expect(page.getByTestId("masked-email-display")).toBeVisible();
    await expect(page.getByRole("button", { name: /Resend OTP/i })).toBeVisible();
    await expect(page.getByRole("button", { name: /^Verify OTP$/i })).toBeVisible();
    await expect(page.getByText(/Expires in 0[45]:\d\d/)).toBeVisible();

    const otpLogo = page.locator('img[alt="SENTINEL ID Logo"]').first();
    await expect(otpLogo).toBeVisible();
    const otpLogoMetrics = await otpLogo.evaluate((el: HTMLImageElement) => {
      const rect = el.getBoundingClientRect();
      return {
        complete: el.complete,
        naturalWidth: el.naturalWidth,
        naturalHeight: el.naturalHeight,
        renderWidth: rect.width,
        renderHeight: rect.height,
        top: rect.top,
      };
    });
    expect(otpLogoMetrics.complete && otpLogoMetrics.naturalWidth > 0).toBe(true);
    expect(otpLogoMetrics.naturalWidth).toBe(otpLogoMetrics.naturalHeight);
    expect(otpLogoMetrics.renderWidth).toBeGreaterThanOrEqual(72);
    expect(Math.abs(otpLogoMetrics.renderWidth - otpLogoMetrics.renderHeight)).toBeLessThanOrEqual(2);

    const headingTop = await page.getByRole("heading", { name: /Verify Your Email/i }).evaluate((el) => el.getBoundingClientRect().top);
    expect(otpLogoMetrics.top).toBeLessThan(headingTop);

    // Dashboard must NOT be accessible while OTP challenge is pending
    await page.goto("/dashboard");
    await expect(page).toHaveURL(/\/login/, { timeout: 15_000 });
    await expect(page.getByRole("heading", { name: "Verify Your Email" })).toBeVisible();

    if (SHOT_DIR) {
      await page.screenshot({ path: `${SHOT_DIR}/public_otp_verify_desktop.png`, fullPage: true });
    }

    // 6. Incorrect OTP rejected, then valid OTP activates email_verified and opens dashboard
    const otp = await waitForNewEmailOtp(email, 0);
    const wrongOtp = otp === "000000" ? "999999" : "000000";
    await fillSixDigitBoxes(page, wrongOtp);
    await page.getByRole("button", { name: /^Verify OTP$/i }).click();
    await expect(page.getByRole("alert").first()).toContainText(/Incorrect verification code/i);

    await fillSixDigitBoxes(page, otp);
    await page.getByRole("button", { name: /^Verify OTP$/i }).click();
    await expect(page).toHaveURL(/\/dashboard$/, { timeout: 15_000 });

    // Standard customer sees screening actions, cannot see Audit Logs
    await expect(page.getByRole("link", { name: /New Screening/i }).first()).toBeVisible();
    await expect(page.getByRole("link", { name: /NEW SCREENING CASE|CREATE FIRST CASE/i }).first()).toBeVisible();
    await expect(page.getByRole("link", { name: /Audit Logs/i })).toHaveCount(0);

    // 7. Logout revokes session and returns to /login
    await page.getByRole("button", { name: /Sign Out/i }).click();
    await expect(page).toHaveURL(/\/login$/, { timeout: 15_000 });
    await page.goto("/dashboard");
    await expect(page).toHaveURL(/\/login/, { timeout: 15_000 });

    // 8. Subsequent login requires a fresh OTP inline on /login even after email_verified=true
    await page.locator("#login-email").fill(email);
    await page.locator("#login-password").fill(pw);
    await page.getByRole("button", { name: /^Login$/i }).click();
    await expect(page.getByRole("heading", { name: "Verify Your Email" })).toBeVisible({ timeout: 15_000 });
    await expect(page).toHaveURL(/\/login(?:\?.*)?$/);

    await page.goto("/dashboard");
    await expect(page).toHaveURL(/\/login/, { timeout: 15_000 });
    await expect(page.getByRole("heading", { name: "Verify Your Email" })).toBeVisible();

    const loginOtp = await waitForNewEmailOtp(email, 1);
    await fillSixDigitBoxes(page, loginOtp);
    await page.getByRole("button", { name: /^Verify OTP$/i }).click();
    await expect(page).toHaveURL(/\/dashboard$/, { timeout: 15_000 });

    // 9. Second isolated customer account can register & log in cleanly with its own OTP
    await page.getByRole("button", { name: /Sign Out/i }).click();
    await expect(page).toHaveURL(/\/login$/, { timeout: 15_000 });

    const tag2 = `${Date.now().toString(36)}b`;
    const email2 = `public.e2e.${tag2}@sentinel-demo.org`;
    const pw2 = `CustE2E!${tag2}9#`;
    await page.goto("/register");
    await page.getByLabel(/Full Name/i).fill("Diya Second");
    await page.getByLabel(/Email Address/i).fill(email2);
    await page.getByLabel(/^Password$/i).fill(pw2);
    await page.getByLabel(/^Confirm Password$/i).fill(pw2);
    await page.getByRole("button", { name: /Create Account/i }).click();
    await expect(page).toHaveURL(/\/login\?registered=1$/, { timeout: 15_000 });
    expect(countInboxFor(email2)).toBe(0);

    await page.locator("#login-email").fill(email2);
    await page.locator("#login-password").fill(pw2);
    await page.getByRole("button", { name: /^Login$/i }).click();
    await expect(page.getByRole("heading", { name: "Verify Your Email" })).toBeVisible({ timeout: 15_000 });
    const otp2 = await waitForNewEmailOtp(email2, 0);
    await fillSixDigitBoxes(page, otp2);
    await page.getByRole("button", { name: /^Verify OTP$/i }).click();
    await expect(page).toHaveURL(/\/dashboard$/, { timeout: 15_000 });

    // 10. Logout, verify /login/verify redirects to /login, and recovery pages render official logo
    await page.getByRole("button", { name: /Sign Out/i }).click();
    await expect(page).toHaveURL(/\/login$/, { timeout: 15_000 });
    await page.goto("/login/verify");
    await expect(page).toHaveURL(/\/login$/, { timeout: 15_000 });
    await page.goto("/forgot-password");
    await expect(page.locator('img[alt="SENTINEL ID Logo"]').first()).toBeVisible();
    await page.goto("/reset-password");
    await expect(page.locator('img[alt="SENTINEL ID Logo"]').first()).toBeVisible();

    expect(consoleErrors.filter((e) => !e.includes("favicon"))).toEqual([]);
  });
});
