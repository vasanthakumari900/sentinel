import { test, expect } from "@playwright/test";

const ADMIN_EMAIL = process.env.E2E_ADMIN_EMAIL || "";
const ADMIN_PASSWORD = process.env.E2E_ADMIN_PASSWORD || "";
const SAMPLE_DOC_PATH = process.env.E2E_SAMPLE_DOC_PATH || "";

test.describe("Screening, Case Governance & Integrity Verification", () => {
  test.beforeEach(async ({ page }) => {
    test.skip(!ADMIN_EMAIL || !ADMIN_PASSWORD, "Set E2E_ADMIN_EMAIL and E2E_ADMIN_PASSWORD.");
    await page.goto("/login");
    await page.getByPlaceholder("operator@sentinel.gov.in").fill(ADMIN_EMAIL);
    await page.getByPlaceholder("••••••••••••").fill(ADMIN_PASSWORD);
    await page.getByRole("button", { name: /SIGN IN|AUTHENTICATE/i }).click();
    await expect(page).toHaveURL(/\/dashboard/);
  });

  test("creates case, uploads synthetic document, runs screening, and renders dossier & governance panels", async ({
    page,
  }) => {
    test.skip(!SAMPLE_DOC_PATH, "Set E2E_SAMPLE_DOC_PATH to a synthetic PNG/PDF test fixture.");
    await page.goto("/screening/new");
    await page.getByPlaceholder(/Intake Review/i).fill("Playwright E2E Synthetic Case");
    await page.setInputFiles('input[type="file"]', SAMPLE_DOC_PATH);
    await page.getByRole("button", { name: /EXECUTE EVIDENCE SCREENING PIPELINE/i }).click();
    await expect(page).toHaveURL(/\/screening\/CAS-/, { timeout: 30_000 });
    await expect(page.getByText(/CASE GOVERNANCE, RUN HISTORY/i)).toBeVisible();
    await expect(page.getByText(/CHECK DUPLICATES/i)).toBeVisible();
  });

  test("renders honest internal ledger status and file hash lookup", async ({ page }) => {
    await page.goto("/ledger");
    await expect(page.getByRole("heading", { name: "Internal Integrity Ledger" })).toBeVisible();
    await expect(page.getByText(/NOT IMPLEMENTED|INTERNAL DB ONLY|NONE/i).first()).toBeVisible();

    await page.goto("/verify");
    await expect(page.getByText(/does not establish document authenticity/i)).toBeVisible();
  });
});
