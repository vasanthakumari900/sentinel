# SENTINEL ID — Playwright E2E Suite

Covers login, invalid login, MFA challenge/verification, protected route redirects, expired-cookie loop prevention, document upload & screening, dossier governance (assignment, closure, two-person risk override request/decision, duplicate check), audit trail chain verification & CSV/JSON export, admin operations, and logout.

## Prerequisites
```bash
cd frontend
npm install -D @playwright/test
npx playwright install chromium
```

## Run Against Isolated Test Servers
Start a disposable test backend (never `backend/sentinel.db`) and the frontend on `http://127.0.0.1:3000`, then run:
```bash
E2E_BASE_URL="http://127.0.0.1:3000" \
E2E_ADMIN_EMAIL="admin@sentinel.example.com" \
E2E_ADMIN_PASSWORD="<test-admin-password>" \
E2E_ADMIN2_EMAIL="admin2@sentinel.example.com" \
E2E_ADMIN2_PASSWORD="<test-admin2-password>" \
E2E_OFFICER_EMAIL="officer@sentinel.example.com" \
E2E_OFFICER_PASSWORD="<test-officer-password>" \
E2E_MFA_EMAIL="mfa@sentinel.example.com" \
E2E_MFA_PASSWORD="<test-mfa-password>" \
E2E_SAMPLE_DOC_PATH="/path/to/synthetic_doc.png" \
npx playwright test --config=e2e/playwright.config.ts --workers=1
```
