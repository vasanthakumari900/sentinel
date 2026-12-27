import { test, expect } from "@playwright/test";
import { signInWithEmailOtp as signIn } from "./helpers/otpAuth";

const ADMIN1_EMAIL = process.env.E2E_ADMIN_EMAIL || "";
const ADMIN1_PASSWORD = process.env.E2E_ADMIN_PASSWORD || "";
const ADMIN2_EMAIL = process.env.E2E_ADMIN2_EMAIL || "";
const ADMIN2_PASSWORD = process.env.E2E_ADMIN2_PASSWORD || "";
const INV_EMAIL = process.env.E2E_INV_EMAIL || "";
const INV_PASSWORD = process.env.E2E_INV_PASSWORD || "";
const OFFICER_EMAIL = process.env.E2E_OFFICER_EMAIL || "";
const OFFICER_PASSWORD = process.env.E2E_OFFICER_PASSWORD || "";
const SAMPLE_DOC_PATH = process.env.E2E_SAMPLE_DOC_PATH || "";
const LEGACY_CASE_ID = process.env.E2E_LEGACY_CASE_ID || "";

test.describe("Phase B.1 Explainable Decision Framework (Live API)", () => {
  test("screens real document, verifies decision panel, evidence tabs, rules, RBAC, dual-control FAIL adjudication, and override", async ({
    page,
    browser,
  }) => {
    test.skip(
      !ADMIN1_EMAIL || !ADMIN1_PASSWORD || !ADMIN2_EMAIL || !ADMIN2_PASSWORD || !INV_EMAIL || !INV_PASSWORD || !OFFICER_EMAIL || !OFFICER_PASSWORD || !SAMPLE_DOC_PATH,
      "Set E2E_ADMIN_*, E2E_ADMIN2_*, E2E_INV_*, E2E_OFFICER_*, and E2E_SAMPLE_DOC_PATH."
    );
    test.setTimeout(120_000);

    const consoleErrors: string[] = [];
    page.on("console", (msg) => {
      if (msg.type() === "error") consoleErrors.push(msg.text());
    });

    // 1. Investigator creates case, uploads marksheet fixture, and runs real screening pipeline
    await signIn(page, INV_EMAIL, INV_PASSWORD);
    await page.goto("/screening/new");
    await page.getByPlaceholder(/Intake Review/i).fill("Playwright Phase B.1 Live Decision");
    await page.setInputFiles('input[type="file"]', SAMPLE_DOC_PATH);
    await page.getByRole("button", { name: /EXECUTE EVIDENCE SCREENING PIPELINE/i }).click();
    await expect(page).toHaveURL(/\/screening\/CAS-/, { timeout: 90_000 });
    const caseIdMatch = page.url().match(/(CAS-[A-Z0-9]+)/);
    expect(caseIdMatch).not.toBeNull();
    const caseId = caseIdMatch![1];

    // 2. Decision panel renders live backend REVIEW decision + evidence tabs + rule explanation
    const panel = page.getByRole("region", { name: /Explainable Screening Decision/i });
    await expect(panel).toBeVisible();
    await expect(panel.getByText("REVIEW", { exact: true }).first()).toBeVisible();
    await expect(panel.getByText(/sentinel-decision-v1\.0/)).toBeVisible();
    await expect(panel.getByText(/AUTOMATED ENGINE/).first()).toBeVisible();

    await panel.getByRole("button", { name: /MISSING \/ N\/A/i }).click();
    await panel.getByRole("button", { name: /INCONCLUSIVE/i }).click();
    await panel.getByRole("button", { name: /SHOW ALL RULES/i }).click();
    await expect(panel.getByText("FAIL-001").first()).toBeVisible();
    await expect(panel.getByText("REV-001").first()).toBeVisible();

    // 3. Investigator sees Review & Adjudication forms, NOT Admin Override form
    await expect(panel.getByText(/RECORD HUMAN REVIEW COMMENT/i)).toBeVisible();
    await expect(panel.getByText(/HUMAN ADJUDICATION/i).first()).toBeVisible();
    await expect(panel.getByText(/ADMINISTRATOR DECISION OVERRIDE/i)).toHaveCount(0);

    await panel.locator("#decision-review-comment").fill("Playwright investigator review observation.");
    await panel.getByRole("button", { name: /SUBMIT REVIEW/i }).click();
    await expect(panel.getByText(/Human review comment recorded/i)).toBeVisible();
    await expect(panel.getByText(/HUMAN-GENERATED — NOT CRYPTOGRAPHIC VERIFICATION/i).first()).toBeVisible();

    // 4. Verification officer (unassigned outsider) gets honest API error / 403
    const officerCtx = await browser.newContext();
    const officerPage = await officerCtx.newPage();
    await signIn(officerPage, OFFICER_EMAIL, OFFICER_PASSWORD);
    await officerPage.goto(`/screening/${caseId}`);
    await expect(
      officerPage.getByText(/cannot modify cases or view unassigned cases|denied|forbidden/i).first()
    ).toBeVisible({ timeout: 15_000 });
    await officerCtx.close();

    // 5. Admin 1 proposes FAIL adjudication with evidence ref -> stays PENDING_SECOND_REVIEW
    const adm1Ctx = await browser.newContext();
    const adm1Page = await adm1Ctx.newPage();
    await signIn(adm1Page, ADMIN1_EMAIL, ADMIN1_PASSWORD);
    await adm1Page.goto(`/screening/${caseId}`);
    const adm1Panel = adm1Page.getByRole("region", { name: /Explainable Screening Decision/i });
    await expect(adm1Panel).toBeVisible();
    await expect(adm1Panel.getByText(/ADMINISTRATOR DECISION OVERRIDE/i)).toBeVisible();

    await adm1Panel.locator("#decision-adj-target").selectOption("FAIL");
    await adm1Panel.locator("#decision-adj-reason").fill("Manual physical inspection detected invalid seal.");
    await adm1Panel.getByRole("button", { name: /SUBMIT ADJUDICATION/i }).click();
    await expect(adm1Panel.getByText(/requires at least one supporting evidence reference/i)).toBeVisible();

    await adm1Panel.locator("#decision-adj-refs").fill("EXT:playwright-seal-check");
    await adm1Panel.getByRole("button", { name: /SUBMIT ADJUDICATION/i }).click();
    await expect(adm1Panel.getByText(/PENDING SECOND-REVIEWER CONFIRMATION/i).first()).toBeVisible();
    await expect(adm1Panel.getByRole("button", { name: /CONFIRM FAIL ADJUDICATION/i })).toHaveCount(0);
    await adm1Ctx.close();

    // 6. Admin 2 (second distinct administrator) confirms FAIL -> becomes active FAIL
    const adm2Ctx = await browser.newContext();
    const adm2Page = await adm2Ctx.newPage();
    await signIn(adm2Page, ADMIN2_EMAIL, ADMIN2_PASSWORD);
    await adm2Page.goto(`/screening/${caseId}`);
    const adm2Panel = adm2Page.getByRole("region", { name: /Explainable Screening Decision/i });
    await expect(adm2Panel.getByRole("button", { name: /CONFIRM FAIL ADJUDICATION/i })).toBeVisible();
    await adm2Panel.locator("#decision-confirm-comment").fill("Second admin concurs with inspection.");
    await adm2Panel.getByRole("button", { name: /CONFIRM FAIL ADJUDICATION/i }).click();
    await expect(adm2Panel.getByText(/FAIL adjudication is now active/i)).toBeVisible();
    await expect(adm2Panel.getByText("FAIL", { exact: true }).first()).toBeVisible();
    await expect(adm2Panel.getByText(/DECISION HISTORY \(4\)/i)).toBeVisible();
    await adm2Ctx.close();

    // 7. Admin 1 checks override validation and transitions history back to REVIEW (v5)
    const adm1bCtx = await browser.newContext();
    const adm1bPage = await adm1bCtx.newPage();
    await signIn(adm1bPage, ADMIN1_EMAIL, ADMIN1_PASSWORD);
    await adm1bPage.goto(`/screening/${caseId}`);
    const adm1bPanel = adm1bPage.getByRole("region", { name: /Explainable Screening Decision/i });
    await adm1bPanel.locator("#decision-override-target").selectOption("REVIEW");
    await adm1bPanel.locator("#decision-override-reason").fill("Reopened pending official certified replacement.");
    await adm1bPanel.getByRole("button", { name: /RECORD OVERRIDE/i }).click();
    await expect(adm1bPanel.getByText(/DECISION HISTORY \(5\)/i)).toBeVisible();
    await expect(adm1bPanel.getByText(/ADMIN OVERRIDE \(HUMAN\)/i).first()).toBeVisible();
    await adm1bCtx.close();

    expect(consoleErrors.filter((e) => !e.includes("favicon"))).toEqual([]);
  });

  test("renders honest empty state on historical case without Phase B decision", async ({ page }) => {
    test.skip(!ADMIN1_EMAIL || !ADMIN1_PASSWORD || !LEGACY_CASE_ID, "Set E2E_ADMIN_* and E2E_LEGACY_CASE_ID.");
    await signIn(page, ADMIN1_EMAIL, ADMIN1_PASSWORD);
    await page.goto(`/screening/${LEGACY_CASE_ID}`);
    await expect(page.getByText(/No Phase B decision record exists for this historical case yet/i)).toBeVisible();
  });
});
