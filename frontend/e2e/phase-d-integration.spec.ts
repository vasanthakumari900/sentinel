import { test, expect } from "@playwright/test";
import { signInWithEmailOtp as signIn } from "./helpers/otpAuth";

const ADMIN_EMAIL = process.env.E2E_ADMIN_EMAIL || "";
const ADMIN_PASSWORD = process.env.E2E_ADMIN_PASSWORD || "";
const OFFICER_EMAIL = process.env.E2E_OFFICER_EMAIL || "";
const OFFICER_PASSWORD = process.env.E2E_OFFICER_PASSWORD || "";
const MULTIPAGE_PDF_PATH = process.env.E2E_MULTIPAGE_PDF_PATH || "";

test.describe("Phase D Operational Integration (Live API)", () => {
  test("verifies dashboard, analytics, history, multi-page PDF screening, stage telemetry, PDF download, audit diagnostics, settings capabilities, and RBAC", async ({
    page,
    browser,
  }) => {
    test.skip(
      !ADMIN_EMAIL || !ADMIN_PASSWORD || !OFFICER_EMAIL || !OFFICER_PASSWORD || !MULTIPAGE_PDF_PATH,
      "Set E2E_ADMIN_*, E2E_OFFICER_*, and E2E_MULTIPAGE_PDF_PATH."
    );
    test.setTimeout(120_000);

    const consoleErrors: string[] = [];
    const failedResponses: string[] = [];
    page.on("console", (msg) => {
      if (msg.type() === "error") consoleErrors.push(msg.text());
    });
    page.on("response", (res) => {
      if (res.status() >= 400 && !res.url().includes("favicon")) {
        failedResponses.push(`${res.status()} ${res.url()}`);
      }
    });

    await signIn(page, ADMIN_EMAIL, ADMIN_PASSWORD);

    // 1. Dashboard Phase B & Phase C KPI strip renders real DB-backed metrics
    await expect(page.getByText(/PHASE B: PASS/i)).toBeVisible();
    await expect(page.getByText(/PHASE B: REVIEW/i)).toBeVisible();
    await expect(page.getByText(/PENDING ADJUDICATIONS/i)).toBeVisible();
    await expect(page.getByText(/PHASE C ASSESSED/i)).toBeVisible();

    // 2. Multi-page PDF screening with live stage-aware telemetry (no static 75%)
    await page.goto("/screening/new");
    await page.getByPlaceholder(/Intake Review/i).fill("Playwright Phase D Multi-Page PDF");
    await page.setInputFiles('input[type="file"]', MULTIPAGE_PDF_PATH);
    await page.getByRole("button", { name: /EXECUTE EVIDENCE SCREENING PIPELINE/i }).click();
    await expect(page.getByTestId("screening-stage-telemetry")).toBeVisible({ timeout: 10_000 });
    await expect(page.getByTestId("screening-stage-telemetry")).not.toContainText("75%");
    await expect(page).toHaveURL(/\/screening\/CAS-/, { timeout: 90_000 });
    const caseIdMatch = page.url().match(/(CAS-[A-Z0-9]+)/);
    expect(caseIdMatch).not.toBeNull();
    const caseId = caseIdMatch![1];

    // 3. Trust assessment panel & PDF report endpoint return Phase B + C content
    await expect(page.getByRole("region", { name: /Evidence-Based Trust Assessment/i })).toBeVisible();
    const pdfResp = await page.request.get(`/api/v1/reports/${caseId}/download`);
    expect(pdfResp.status()).toBe(200);
    expect(pdfResp.headers()["content-type"]).toContain("application/pdf");
    const pdfBytes = await pdfResp.body();
    expect(pdfBytes.length).toBeGreaterThan(1000);

    // 4. History page displays Decision filter + Phase B/C summaries
    await page.goto("/history");
    await expect(page.getByLabel("Filter cases by decision")).toBeVisible();
    await expect(page.getByText(caseId).first()).toBeVisible();
    await page.getByLabel("Filter cases by decision").selectOption("REVIEW");
    await expect(page.getByText(caseId).first()).toBeVisible();

    // 5. Analytics displays real Phase B & Phase C distributions
    await page.goto("/analytics");
    await expect(page.getByText(/PHASE B DECISION & ADJUDICATION SUMMARY/i)).toBeVisible();
    await expect(page.getByText(/PHASE C — TRUST SCORE, COVERAGE & CATEGORY AVAILABILITY/i)).toBeVisible();
    await expect(page.getByText(/CRYPTOGRAPHIC_VERIFICATION/i)).toBeVisible();

    // 6. Audit diagnostic UI exposes prev_hash continuity & HMAC verification classification
    await page.goto("/audit");
    await page.getByRole("button", { name: /VERIFY HMAC CHAIN/i }).click();
    await expect(page.getByText(/PREV-HASH CONTINUITY:/i)).toBeVisible();
    await expect(page.getByText(/HMAC VERIFICATION:/i)).toBeVisible();

    // 7. Settings displays read-only backend capability readiness statuses
    await page.goto("/settings");
    const capRegion = page.getByRole("region", { name: /Verification Capability Readiness/i });
    await expect(capRegion).toBeVisible();
    await expect(capRegion.getByText(/ICAO CSCA Certificates/i)).toBeVisible();
    await expect(capRegion.getByText(/Signed QR Verification Keys/i)).toBeVisible();
    await expect(capRegion.getByText(/NOT_SUPPORTED/i).first()).toBeVisible();

    // 8. Unassigned verification officer blocked from screening status polling & PDF report
    const offCtx = await browser.newContext();
    const offPage = await offCtx.newPage();
    await signIn(offPage, OFFICER_EMAIL, OFFICER_PASSWORD);
    const statusDenied = await offPage.request.get(`/api/v1/screening/status/${caseId}`);
    expect(statusDenied.status()).toBe(403);
    const pdfDenied = await offPage.request.get(`/api/v1/reports/${caseId}/download`);
    expect(pdfDenied.status()).toBe(403);
    await offCtx.close();

    expect(consoleErrors.filter((e) => !e.includes("favicon"))).toEqual([]);
    expect(failedResponses).toEqual([]);
  });
});
