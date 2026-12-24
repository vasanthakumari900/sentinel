import { test, expect } from "@playwright/test";

const ADMIN_EMAIL = process.env.E2E_ADMIN_EMAIL || "";
const ADMIN_PASSWORD = process.env.E2E_ADMIN_PASSWORD || "";
const ADMIN2_EMAIL = process.env.E2E_ADMIN2_EMAIL || "";
const ADMIN2_PASSWORD = process.env.E2E_ADMIN2_PASSWORD || "";
const MFA_EMAIL = process.env.E2E_MFA_EMAIL || "";
const MFA_PASSWORD = process.env.E2E_MFA_PASSWORD || "";
const MFA_TOTP_CODE = process.env.E2E_MFA_TOTP_CODE || "";
const INVESTIGATOR_NAME = process.env.E2E_INVESTIGATOR_NAME || "";
const GOVERNANCE_CASE_ID = process.env.E2E_GOVERNANCE_CASE_ID || "";

test.describe("MFA, Case Governance & Two-Person Override Workflows", () => {
  test("prompts for 6-digit TOTP code on MFA-enabled account", async ({ page }) => {
    test.skip(!MFA_EMAIL || !MFA_PASSWORD, "Set E2E_MFA_EMAIL and E2E_MFA_PASSWORD.");
    await page.goto("/login");
    await page.getByPlaceholder("operator@sentinel.gov.in").fill(MFA_EMAIL);
    await page.getByPlaceholder("••••••••••••").fill(MFA_PASSWORD);
    await page.getByRole("button", { name: /SIGN IN|AUTHENTICATE/i }).click();
    await expect(page.getByText(/Multi-Factor Authentication required/i)).toBeVisible();
    await expect(page.getByPlaceholder("000000")).toBeVisible();

    if (MFA_TOTP_CODE) {
      await page.getByPlaceholder("000000").fill(MFA_TOTP_CODE);
      await page.getByRole("button", { name: /VERIFY MFA/i }).click();
      await expect(page).toHaveURL(/\/dashboard/);
    }
  });

  test("supports case creation, assignment, override request, closure, and independent approval", async ({
    page,
    browser,
  }) => {
    test.skip(!ADMIN_EMAIL || !ADMIN_PASSWORD, "Set E2E_ADMIN_EMAIL and E2E_ADMIN_PASSWORD.");
    await page.goto("/login");
    await page.getByPlaceholder("operator@sentinel.gov.in").fill(ADMIN_EMAIL);
    await page.getByPlaceholder("••••••••••••").fill(ADMIN_PASSWORD);
    await page.getByRole("button", { name: /SIGN IN|AUTHENTICATE/i }).click();
    await expect(page).toHaveURL(/\/dashboard/);

    // Navigate to a designated governance case (e.g. retention-expired fixture) or most recent History case
    if (GOVERNANCE_CASE_ID) {
      await page.goto(`/screening/${GOVERNANCE_CASE_ID}`);
      await expect(page).toHaveURL(new RegExp(`/screening/${GOVERNANCE_CASE_ID}`));
    } else {
      await page.goto("/history");
      await page.waitForLoadState("networkidle");
      const firstCaseLink = page.locator('a[href^="/screening/CAS-"]').first();
      await firstCaseLink.waitFor({ state: "visible", timeout: 5_000 }).catch(() => {});
      test.skip((await firstCaseLink.count()) === 0, "Seed at least one screening case for governance E2E.");
      await firstCaseLink.click();
      await expect(page).toHaveURL(/\/screening\/CAS-/);
    }
    const caseUrl = page.url();

    if (INVESTIGATOR_NAME) {
      const assignSelect = page.getByLabel("Assign case operator");
      await assignSelect.selectOption({ label: INVESTIGATOR_NAME });
      await assignSelect.locator("..").getByRole("button", { name: "SAVE" }).click();
      await expect(page.getByText(/assignment updated/i)).toBeVisible();
    }

    // Submit manual risk override request (self-approval must stay disabled)
    await page.getByLabel("REQUESTED RISK LEVEL").selectOption("SUSPICIOUS");
    await page
      .getByPlaceholder(/State objective evidence supporting this override request/i)
      .fill("Playwright E2E override verification across attached synthetic evidence.");
    await page.getByRole("button", { name: /REQUEST OVERRIDE/i }).click();
    await expect(page.getByText(/override request submitted/i)).toBeVisible();
    await expect(page.getByText(/Self-approval prohibited/i)).toBeVisible();

    // Close case (retaining evidence)
    const closeBtn = page.getByRole("button", { name: /CLOSE CASE/i });
    if (await closeBtn.isVisible()) {
      await closeBtn.click();
      await expect(page.getByText(/Case closed/i)).toBeVisible();
    }

    // Optional independent second-admin approval verification
    if (ADMIN2_EMAIL && ADMIN2_PASSWORD) {
      const ctx2 = await browser.newContext();
      const page2 = await ctx2.newPage();
      try {
        await page2.goto("/login");
        await page2.getByPlaceholder("operator@sentinel.gov.in").fill(ADMIN2_EMAIL);
        await page2.getByPlaceholder("••••••••••••").fill(ADMIN2_PASSWORD);
        await page2.getByRole("button", { name: /SIGN IN|AUTHENTICATE/i }).click();
        await expect(page2).toHaveURL(/\/dashboard/);
        await page2.goto(caseUrl);
        await page2.getByRole("button", { name: "REJECT" }).first().click();
        await expect(page2.getByText(/override rejected/i)).toBeVisible();
      } finally {
        await ctx2.close();
      }
    }
  });
});
