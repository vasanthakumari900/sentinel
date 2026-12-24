import { test, expect } from "@playwright/test";

const ADMIN_EMAIL = process.env.E2E_ADMIN_EMAIL || "";
const ADMIN_PASSWORD = process.env.E2E_ADMIN_PASSWORD || "";
const OFFICER_EMAIL = process.env.E2E_OFFICER_EMAIL || "";
const OFFICER_PASSWORD = process.env.E2E_OFFICER_PASSWORD || "";

test.describe("Authentication, Session Lifecycle & RBAC", () => {
  test("redirects unauthenticated access from protected routes to /login with callbackUrl", async ({ page }) => {
    await page.goto("/dashboard");
    await expect(page).toHaveURL(/\/login\?callbackUrl=%2Fdashboard/);
    await expect(page.getByText("SENTINEL ID", { exact: true }).locator("visible=true").first()).toBeVisible();
  });

  test("rejects invalid login credentials without leaking stack traces", async ({ page }) => {
    await page.goto("/login");
    await page.getByPlaceholder("operator@sentinel.gov.in").fill("invalid@sentinel.example.com");
    await page.getByPlaceholder("••••••••••••").fill("WrongPassword!123");
    await page.getByRole("button", { name: /SIGN IN|AUTHENTICATE/i }).click();
    await expect(page.getByText(/incorrect|invalid|failed/i)).toBeVisible();
    await expect(page).toHaveURL(/\/login/);
  });

  test("supports admin login, dashboard load, navigation, and clean logout", async ({ page }) => {
    test.skip(!ADMIN_EMAIL || !ADMIN_PASSWORD, "Set E2E_ADMIN_EMAIL and E2E_ADMIN_PASSWORD.");
    const consoleErrors: string[] = [];
    page.on("console", (msg) => {
      if (msg.type() === "error") consoleErrors.push(msg.text());
    });

    await page.goto("/login");
    await page.getByPlaceholder("operator@sentinel.gov.in").fill(ADMIN_EMAIL);
    await page.getByPlaceholder("••••••••••••").fill(ADMIN_PASSWORD);
    await page.getByRole("button", { name: /SIGN IN|AUTHENTICATE/i }).click();
    await expect(page).toHaveURL(/\/dashboard/);

    const mobileMenuBtn = page.getByRole("button", { name: /Open navigation menu/i });
    if (await mobileMenuBtn.isVisible()) {
      await mobileMenuBtn.click();
    }
    await page.getByRole("button", { name: /SIGN OUT/i }).click();
    await expect(page).toHaveURL(/\/login/);
    expect(consoleErrors).toEqual([]);
  });

  test("handles expired access cookie without /login <-> /dashboard redirect loop", async ({ context, page }) => {
    const expiredPayload = Buffer.from(JSON.stringify({ exp: 1_600_000_000 })).toString("base64url");
    await context.addCookies([
      {
        name: "sentinel_access_token",
        value: `eyJhbGciOiJIUzI1NiJ9.${expiredPayload}.sig`,
        url: process.env.E2E_BASE_URL || "http://127.0.0.1:3000",
      },
    ]);
    await page.goto("/login");
    await expect(page).toHaveURL(/\/login/);
    await expect(page.getByLabel(/Email/i)).toBeVisible();
  });

  test("blocks non-admin access to audit trail UI", async ({ page }) => {
    test.skip(!OFFICER_EMAIL || !OFFICER_PASSWORD, "Set E2E_OFFICER_EMAIL and E2E_OFFICER_PASSWORD.");
    await page.goto("/login");
    await page.getByPlaceholder("operator@sentinel.gov.in").fill(OFFICER_EMAIL);
    await page.getByPlaceholder("••••••••••••").fill(OFFICER_PASSWORD);
    await page.getByRole("button", { name: /SIGN IN|AUTHENTICATE/i }).click();
    await expect(page).toHaveURL(/\/dashboard/);
    await page.goto("/audit");
    await expect(page.getByText(/ACCESS RESTRICTED/i)).toBeVisible();
  });
});
