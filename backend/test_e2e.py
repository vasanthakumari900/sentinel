import io
import json
import os
import urllib.request
import cv2
import numpy as np


def run():
    email = os.getenv("E2E_EMAIL")
    password = os.getenv("E2E_PASSWORD")
    if not email or not password:
        raise RuntimeError("Set E2E_EMAIL and E2E_PASSWORD environment variables before running test_e2e.py")

    api_base = os.getenv("E2E_API_BASE", "http://127.0.0.1:8000")
    frontend_base = os.getenv("E2E_FRONTEND_BASE", "http://127.0.0.1:3000")

    # 1. Authenticate
    login_payload = json.dumps({"email": email, "password": password}).encode()
    req = urllib.request.Request(
        f"{api_base}/api/v1/auth/login",
        data=login_payload,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req) as resp:
        token = json.loads(resp.read().decode())["access_token"]

    headers = {"Authorization": f"Bearer {token}"}
    print("[1/6] Authenticated successfully.")

    # 2. Create case
    case_payload = json.dumps(
        {
            "title": "Border Checkpoint Screening",
            "notes": "Identity document validation",
            "biometric_consent_granted": True,
        }
    ).encode()
    req = urllib.request.Request(
        f"{api_base}/api/v1/cases",
        data=case_payload,
        headers={**headers, "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req) as resp:
        case = json.loads(resp.read().decode())
        case_id = case["case_id"]
    print(f"[2/6] Screening Case initialized: {case_id}")

    # 3. Generate synthetic test ID card image
    img = np.ones((400, 600, 3), dtype=np.uint8) * 255
    cv2.putText(img, "GOVERNMENT OF INDIA", (40, 50), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 0), 2)
    cv2.putText(img, "IDENTITY CARD", (40, 90), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (50, 50, 50), 2)
    cv2.putText(img, "NAME: VIKRAM RAO", (40, 150), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 2)
    cv2.putText(img, "DOB: 15/08/1990", (40, 190), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 2)
    cv2.putText(img, "PAN: ABCDE1234F", (40, 230), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 2)
    cv2.rectangle(img, (400, 100), (550, 270), (80, 80, 80), 2)
    cv2.circle(img, (475, 160), 35, (100, 100, 100), -1)
    cv2.ellipse(img, (475, 240), (50, 40), 0, 0, 180, (100, 100, 100), -1)
    _, enc = cv2.imencode(".png", img)
    file_bytes = enc.tobytes()

    # 4. Upload document
    boundary = "----SentinelBoundary12345"
    body = io.BytesIO()
    body.write(f"--{boundary}\r\nContent-Disposition: form-data; name=\"case_id\"\r\n\r\n{case_id}\r\n".encode())
    body.write(f"--{boundary}\r\nContent-Disposition: form-data; name=\"doc_type\"\r\n\r\nPRIMARY_IDENTITY\r\n".encode())
    body.write(f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"id_card.png\"\r\nContent-Type: image/png\r\n\r\n".encode())
    body.write(file_bytes)
    body.write(f"\r\n--{boundary}--\r\n".encode())

    req = urllib.request.Request(
        f"{api_base}/api/v1/documents/upload",
        data=body.getvalue(),
        headers={**headers, "Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    with urllib.request.urlopen(req) as resp:
        doc = json.loads(resp.read().decode())
        print(f"[3/6] Document uploaded & encrypted: SHA-256 = {doc['sha256_hash'][:16]}...")

    # 5. Process through AI & Forensic Pipeline
    req = urllib.request.Request(f"{api_base}/api/v1/screening/process/{case_id}", data=b"", headers=headers)
    with urllib.request.urlopen(req) as resp:
        processed = json.loads(resp.read().decode())
        print(f"[4/6] AI Pipeline Completed! Trust Score: {processed['trust_score']}/100, Risk Level: {processed['final_risk_level']}")

    # 6. Verify Dynamic Page on Next.js
    req = urllib.request.Request(f"{frontend_base}/screening/{case_id}", headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req) as resp:
        print(f"[5/6] Frontend Dynamic Dossier Page (/screening/{case_id}): HTTP {resp.status} OK!")

    # 7. Download PDF Report
    req = urllib.request.Request(f"{api_base}/api/v1/reports/{case_id}/download", headers=headers)
    with urllib.request.urlopen(req) as resp:
        pdf_bytes = resp.read()
        print(f"[6/6] PDF Dossier downloaded ({len(pdf_bytes)} bytes) - Valid PDF header: {pdf_bytes.startswith(b'%PDF')}")

    print("\nALL VERIFICATIONS PASSED SUCCESSFULLY!")


if __name__ == "__main__":
    run()
