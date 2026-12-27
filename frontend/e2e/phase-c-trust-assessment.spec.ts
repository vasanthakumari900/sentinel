import { test, expect } from "@playwright/test";
import { signInWithEmailOtp as signIn } from "./helpers/otpAuth";

const ADMIN_EMAIL = process.env.E2E_ADMIN_EMAIL || "";
const ADMIN_PASSWORD = process.env.E2E_ADMIN_PASSWORD || "";
const INV_EMAIL = process.env.E2E_INV_EMAIL || "";
const INV_PASSWORD = process.env.E2E_INV_PASSWORD || "";
const OFFICER_EMAIL = process.env.E2E_OFFICER_EMAIL || "";
const OFFICER_PASSWORD = process.env.E2E_OFFICER_PASSWORD || "";
const SAMPLE_DOC_PATH = process.env.E2E_SAMPLE_DOC_PATH || "";
const LEGACY_CASE_ID = process.env.E2E_LEGACY_CASE_ID || "";

test.describe("Phase C Evidence-Based Trust Assessment (Live API)", () => {
  test("screens real document and verifies score, 7 categories, evidence expansion, missing evidence, history, and RBAC", async ({
    page,
    browser,
  }) => {
    test.skip(
      !ADMIN_EMAIL || !ADMIN_PASSWORD || !INV_EMAIL || !INV_PASSWORD || !OFFICER_EMAIL || !OFFICER_PASSWORD || !SAMPLE_DOC_PATH,
      "Set E2E_ADMIN_*, E2E_INV_*, E2E_OFFICER_*, and E2E_SAMPLE_DOC_PATH."
    );
    test.setTimeout(120_000);

    const consoleErrors: string[] = [];
    page.on("console", (msg) => {
      if (msg.type() === "error") consoleErrors.push(msg.text());
    });

    // 1. Investigator uploads synthetic document and runs real screening pipeline
    await signIn(page, INV_EMAIL, INV_PASSWORD);
    await page.goto("/screening/new");
    await page.getByPlaceholder(/Intake Review/i).fill("Playwright Phase C Live Trust Assessment");
    await page.setInputFiles('input[type="file"]', SAMPLE_DOC_PATH);
    await page.getByRole("button", { name: /EXECUTE EVIDENCE SCREENING PIPELINE/i }).click();
    await expect(page).toHaveURL(/\/screening\/CAS-/, { timeout: 90_000 });
    const caseIdMatch = page.url().match(/(CAS-[A-Z0-9]+)/);
    expect(caseIdMatch).not.toBeNull();
    const caseId = caseIdMatch![1];

    // 2. TrustAssessmentPanel renders real backend Phase C assessment alongside Phase B DecisionPanel
    const trustPanel = page.getByRole("region", { name: /Evidence-Based Trust Assessment/i });
    await expect(trustPanel).toBeVisible({ timeout: 20_000 });
    await expect(trustPanel.getByText(/sentinel-trust-v1\.0/).first()).toBeVisible();
    await expect(trustPanel.getByText(/evidence-trust-engine-1\.0\.0/)).toBeVisible();
    await expect(trustPanel.getByText(/AUTHENTICITY NOT VERIFIED/)).toBeVisible();
    await expect(trustPanel.getByText(/never overrides the Phase B/i)).toBeVisible();

    // 3. Separate coverage and completeness meters rendered honestly
    await expect(trustPanel.getByText("Verification Coverage", { exact: true })).toBeVisible();
    await expect(trustPanel.getByText("Evidence Completeness", { exact: true })).toBeVisible();

    // 4. All 7 evidence categories are rendered with provisional weights and explanations
    for (const label of [
      "Cryptographic Verification",
      "External Authoritative Verification",
      "Document Integrity",
      "Identity Consistency",
      "Document Structure",
      "Image Forensics",
      "Biometric Verification",
    ]) {
      await expect(trustPanel.getByText(label, { exact: true })).toBeVisible();
    }

    // 5. Expanding a category reveals evidence item metadata
    await trustPanel.getByRole("button", { name: /Document Integrity/i }).click();
    await expect(trustPanel.getByText(/RELIABILITY:/i).first()).toBeVisible();

    // 6. Immutable assessment history shows v1
    await expect(trustPanel.getByText(/Immutable Assessment History \(1\)/i)).toBeVisible();

    // 7. Missing / unavailable capability disclosures are visible
    await expect(trustPanel.getByText(/No external government\/issuer registry integration is configured/i)).toBeVisible();

    // 8. Admin can inspect the same assessment + API endpoints return valid JSON
    const admCtx = await browser.newContext();
    const admPage = await admCtx.newPage();
    await signIn(admPage, ADMIN_EMAIL, ADMIN_PASSWORD);
    await admPage.goto(`/screening/${caseId}`);
    const admPanel = admPage.getByRole("region", { name: /Evidence-Based Trust Assessment/i });
    await expect(admPanel).toBeVisible();
    await expect(admPanel.getByText(/sentinel-trust-v1\.0/).first()).toBeVisible();
    const policyResp = await admPage.request.get("/api/v1/trust-assessment/policy");
    expect(policyResp.status()).toBe(200);
    const policyBody = await policyResp.json();
    expect(policyBody.policy_version).toBe("sentinel-trust-v1.0");
    await admCtx.close();

    // 9. Unassigned verification officer receives 403 / denied state
    const officerCtx = await browser.newContext();
    const officerPage = await officerCtx.newPage();
    await signIn(officerPage, OFFICER_EMAIL, OFFICER_PASSWORD);
    const deniedResp = await officerPage.request.get(`/api/v1/cases/${caseId}/trust-assessment`);
    expect(deniedResp.status()).toBe(403);
    await officerPage.goto(`/screening/${caseId}`);
    await expect(
      officerPage.getByText(/cannot modify cases or view unassigned cases|denied|forbidden/i).first()
    ).toBeVisible({ timeout: 15_000 });
    await officerCtx.close();

    expect(consoleErrors.filter((e) => !e.includes("favicon"))).toEqual([]);
  });

  test("renders honest empty state on historical case without Phase C trust assessment", async ({ page }) => {
    test.skip(!ADMIN_EMAIL || !ADMIN_PASSWORD || !LEGACY_CASE_ID, "Set E2E_ADMIN_* and E2E_LEGACY_CASE_ID.");
    await signIn(page, ADMIN_EMAIL, ADMIN_PASSWORD);
    await page.goto(`/screening/${LEGACY_CASE_ID}`);
    const trustPanel = page.getByRole("region", { name: /Evidence-Based Trust Assessment/i });
    await expect(trustPanel).toBeVisible();
    await expect(
      trustPanel.getByText(/No Phase C evidence-based trust assessment exists for this case/i)
    ).toBeVisible();
  });
});
