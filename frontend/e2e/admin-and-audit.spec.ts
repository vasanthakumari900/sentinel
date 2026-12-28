import { test, expect } from "@playwright/test";
import { signInWithEmailOtp } from "./helpers/otpAuth";

const ADMIN_EMAIL = process.env.E2E_ADMIN_EMAIL || "";
const ADMIN_PASSWORD = process.env.E2E_ADMIN_PASSWORD || "";

test.describe("Administrator Operations & Audit Governance", () => {
  test.beforeEach(async ({ page }) => {
    test.skip(!ADMIN_EMAIL || !ADMIN_PASSWORD, "Set E2E_ADMIN_EMAIL and E2E_ADMIN_PASSWORD.");
    await signInWithEmailOtp(page, ADMIN_EMAIL, ADMIN_PASSWORD);
  });

  test("verifies audit chain display and CSV/JSON export controls", async ({ page }) => {
    await page.goto("/audit");
    await expect(page.getByText("System Audit Trail")).toBeVisible();
    await page.getByRole("button", { name: /VERIFY HMAC CHAIN/i }).click();
    await expect(page.getByText(/CHECKED \/ HMAC-VERIFIED:/i)).toBeVisible();
    await expect(page.getByRole("button", { name: "CSV" })).toBeVisible();
    await expect(page.getByRole("button", { name: "JSON" })).toBeVisible();
  });

  test("loads admin user management, retention, key status, and runtime readiness panels", async ({ page }) => {
    await page.goto("/settings");
    await expect(page.getByText(/OPERATOR & RBAC MANAGEMENT/i)).toBeVisible();
    await expect(page.getByText(/RETENTION & LEGAL HOLD STATUS/i)).toBeVisible();
    await expect(page.getByText("ENCRYPTION KEY STATUS", { exact: true })).toBeVisible();
    await expect(page.getByText(/RUNTIME READINESS/i)).toBeVisible();
    await expect(page.getByText(/NOT_IMPLEMENTED/i).first()).toBeVisible();
  });
});
