import io
import json
import os
import random
from pathlib import Path
from typing import Any, Dict, List, Union
import cv2
import numpy as np
from PIL import Image, ImageDraw
import qrcode
from reportlab.lib.pagesizes import letter
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas
from app.services.ai.mrz_service import mrz_service

EVAL_ROOT = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = Path(__file__).resolve().parents[2]
DATASETS_DIR = os.path.join(EVAL_ROOT, "datasets")


def to_repo_relative_posix(path: Union[str, Path]) -> str:
    """Converts a path inside the repository to a portable POSIX relative path."""
    resolved = Path(path).resolve()
    try:
        return resolved.relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return Path(path).as_posix()


def _make_text_pdf_bytes(lines: List[str]) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    c.setFont("Helvetica", 12)
    y = 740
    for line in lines:
        c.drawString(54, y, line)
        y -= 22
    c.save()
    return buf.getvalue()


def _make_raster_only_pdf_bytes(lines: List[str]) -> bytes:
    img = np.ones((400, 640, 3), dtype=np.uint8) * 255
    y = 55
    for line in lines:
        cv2.putText(img, line, (30, y), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 2)
        y += 50
    pil_img = Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
    img_buf = io.BytesIO()
    pil_img.save(img_buf, format="PNG")
    img_buf.seek(0)

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    c.drawImage(ImageReader(img_buf), 54, 340, width=480, height=300)
    c.save()
    return buf.getvalue()


def generate_ocr_pdf_dataset(base_dir: str) -> Dict[str, Any]:
    """Generates synthetic PDFs covering valid structured cards, invalid/malformed fields, and raster-only PDFs."""
    out_dir = os.path.join(base_dir, "ocr_pdfs")
    os.makedirs(out_dir, exist_ok=True)
    records: List[Dict[str, Any]] = []

    # 1. Valid synthetic PAN cards (8)
    for i in range(1, 9):
        doc_num = f"SYNPT{i:04d}{'ABCDEFGH'[i - 1]}"
        name = f"SYNTHETIC APPLICANT {chr(64 + i)}"
        dob = f"{10 + i:02d}/0{min(9, i)}/199{i % 10}"
        gender = "MALE" if i % 2 == 1 else "FEMALE"
        lines = [
            "GOVERNMENT OF INDIA",
            "INCOME TAX DEPARTMENT",
            "PERMANENT ACCOUNT NUMBER",
            doc_num,
            f"Name: {name}",
            f"DOB: {dob}",
            f"Gender: {gender}",
        ]
        filename = f"valid_pan_{i:02d}.pdf"
        path = os.path.join(out_dir, filename)
        with open(path, "wb") as f:
            f.write(_make_text_pdf_bytes(lines))
        records.append(
            {
                "sample_id": f"ocr_valid_pan_{i:02d}",
                "file_path": to_repo_relative_posix(path),
                "category": "valid_pan",
                "has_text_stream": True,
                "has_valid_id": True,
                "expected_transcript": "\n".join(lines),
                "expected_document_number": doc_num,
                "expected_document_type_hint": "TAX_IDENTITY_PAN",
                "expected_name": name,
                "expected_dob": dob,
                "expected_gender": gender,
            }
        )

    # 2. Valid synthetic Aadhaar-format layouts (8)
    for i in range(1, 9):
        doc_num = f"9000 0000 0{i:03d}"
        name = f"TEST SUBJECT {chr(72 + i)}"
        dob = f"{12 + i:02d}/0{(i % 9) + 1}/198{i % 10}"
        gender = "FEMALE" if i % 2 == 0 else "MALE"
        lines = [
            "UNIQUE IDENTIFICATION AUTHORITY DEMO",
            "SYNTHETIC AADHAAR FORMAT TEST",
            doc_num,
            f"Name: {name}",
            f"DOB: {dob}",
            f"Gender: {gender}",
        ]
        filename = f"valid_aadhaar_{i:02d}.pdf"
        path = os.path.join(out_dir, filename)
        with open(path, "wb") as f:
            f.write(_make_text_pdf_bytes(lines))
        records.append(
            {
                "sample_id": f"ocr_valid_aadhaar_{i:02d}",
                "file_path": to_repo_relative_posix(path),
                "category": "valid_aadhaar",
                "has_text_stream": True,
                "has_valid_id": True,
                "expected_transcript": "\n".join(lines),
                "expected_document_number": doc_num,
                "expected_document_type_hint": "NATIONAL_ID_AADHAAR",
                "expected_name": name,
                "expected_dob": dob,
                "expected_gender": gender,
            }
        )

    # 3. Valid synthetic Passport layouts (8)
    for i in range(1, 9):
        doc_num = f"T{1000000 + i}"
        name = f"SAMPLE PASSENGER {chr(80 + i)}"
        dob = f"0{i}/11/199{i % 10}"
        gender = "MALE" if i % 2 == 0 else "FEMALE"
        lines = [
            "REPUBLIC OF UTOPIA PASSPORT",
            f"Passport No: {doc_num}",
            f"Name: {name}",
            f"DOB: {dob}",
            f"Gender: {gender}",
        ]
        filename = f"valid_passport_{i:02d}.pdf"
        path = os.path.join(out_dir, filename)
        with open(path, "wb") as f:
            f.write(_make_text_pdf_bytes(lines))
        records.append(
            {
                "sample_id": f"ocr_valid_passport_{i:02d}",
                "file_path": to_repo_relative_posix(path),
                "category": "valid_passport",
                "has_text_stream": True,
                "has_valid_id": True,
                "expected_transcript": "\n".join(lines),
                "expected_document_number": doc_num,
                "expected_document_type_hint": "PASSPORT",
                "expected_name": name,
                "expected_dob": dob,
                "expected_gender": gender,
            }
        )

    # 4. Invalid / malformed document fields (12)
    invalid_cases = [
        ("bad_id_format", ["SYNTHETIC TEST DOCUMENT", "ID NO: BAD-99-XYZ", "Name: SAMPLE ONE", "DOB: 01/01/1990"]),
        ("short_pan", ["INCOME TAX SAMPLE", "PAN: ABCD123F", "Name: SAMPLE TWO", "DOB: 02/02/1991"]),
        ("numeric_prefix_passport", ["PASSPORT DEMO", "NO: 12345678", "Name: SAMPLE THREE", "DOB: 03/03/1992"]),
        ("letters_in_aadhaar", ["UID DEMO", "NO: 9000 ABCD 0001", "Name: SAMPLE FOUR", "DOB: 04/04/1993"]),
        ("missing_id_and_dob", ["SYNTHETIC RECORD", "Applicant Reference File", "Status Active"]),
        ("iso_dob_only", ["IDENTITY RECORD", "Name: SAMPLE SIX", "DOB: 1994-07-21", "REF: NOID"]),
        ("fathers_name_only", ["SYNTHETIC RECORD", "FATHER'S NAME: GUARDIAN ALPHA", "REF: NONAME"]),
        ("broken_spacing_id", ["SYNTHETIC ID", "9000-0000-0099", "Name: SAMPLE EIGHT"]),
        ("bad_prefix_pan", ["tax notice", "pan: 12AB34567C", "name: sample nine", "dob: 05/05/1995"]),
        ("oversized_digits", ["SYNTHETIC REF", "SERIAL: 9999999999999999", "Name: SAMPLE TEN"]),
        ("empty_text_only_header", ["TEST HEADER ONLY"]),
        ("punctuation_corrupted_id", ["DOCUMENT", "ID: SYN*1234#Z", "Name: SAMPLE TWELVE"]),
    ]
    for idx, (cat, lines) in enumerate(invalid_cases, start=1):
        filename = f"invalid_fields_{idx:02d}.pdf"
        path = os.path.join(out_dir, filename)
        with open(path, "wb") as f:
            f.write(_make_text_pdf_bytes(lines))
        # Note: lowercase_pan_like actually tests case-insensitive uppercase normalization in OCRService!
        # Expected has_valid_id is False for all malformed patterns EXCEPT if OCRService intentionally matches normalized text
        # Keeping strict ground truth: none of the 12 invalid samples represent a cleanly formatted valid identity document.
        records.append(
            {
                "sample_id": f"ocr_invalid_{idx:02d}_{cat}",
                "file_path": to_repo_relative_posix(path),
                "category": "invalid_fields",
                "has_text_stream": True,
                "has_valid_id": False,
                "expected_transcript": "\n".join(lines),
                "expected_document_number": None,
                "expected_document_type_hint": None,
                "expected_name": None,
                "expected_dob": None,
                "expected_gender": None,
            }
        )

    # 5. Raster-only image PDFs without text streams (4) - tests native PDF fallback limit without OCR weights
    for i in range(1, 5):
        doc_num = f"SYNR{i:04d}K"
        lines = [
            "SYNTHETIC RASTER PDF",
            f"PAN: {doc_num}",
            f"NAME: RASTER USER {i}",
            f"DOB: 0{i}/06/1994",
        ]
        filename = f"raster_only_{i:02d}.pdf"
        path = os.path.join(out_dir, filename)
        with open(path, "wb") as f:
            f.write(_make_raster_only_pdf_bytes(lines))
        records.append(
            {
                "sample_id": f"ocr_raster_pdf_{i:02d}",
                "file_path": to_repo_relative_posix(path),
                "category": "raster_only_pdf",
                "has_text_stream": False,
                "has_valid_id": True,
                "expected_transcript": "\n".join(lines),
                "expected_document_number": doc_num,
                "expected_document_type_hint": "TAX_IDENTITY_PAN",
                "expected_name": f"RASTER USER {i}",
                "expected_dob": f"0{i}/06/1994",
                "expected_gender": None,
            }
        )

    return {
        "dataset": "ocr_pdf",
        "generated_binary_directory": to_repo_relative_posix(out_dir),
        "binary_files_committed": False,
        "total": len(records),
        "records": records,
    }


def _render_qr_card(payload: str, visible_lines: List[str], scale: float = 1.0, jpeg_quality: int = 0) -> bytes:
    canvas_img = Image.new("RGB", (720, 420), (255, 255, 255))
    draw = ImageDraw.Draw(canvas_img)
    y = 40
    for line in visible_lines:
        draw.text((32, y), line, fill=(10, 10, 10))
        y += 38

    qr = qrcode.QRCode(version=None, error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=4, border=4)
    qr.add_data(payload)
    qr.make(fit=True)
    qr_img = qr.make_image(fill_color="black", back_color="white").convert("RGB")
    qr_img = qr_img.resize((220, 220), Image.Resampling.NEAREST)
    canvas_img.paste(qr_img, (460, 100))

    if scale != 1.0:
        canvas_img = canvas_img.resize((int(720 * scale), int(420 * scale)), Image.Resampling.BILINEAR)

    buf = io.BytesIO()
    if jpeg_quality > 0:
        canvas_img.save(buf, format="JPEG", quality=jpeg_quality)
    else:
        canvas_img.save(buf, format="PNG")
    return buf.getvalue()


def generate_qr_dataset(base_dir: str) -> Dict[str, Any]:
    out_dir = os.path.join(base_dir, "qr_cards")
    os.makedirs(out_dir, exist_ok=True)
    records: List[Dict[str, Any]] = []

    # 1. Consistent plain + XML QR cards (15: 5 plain, 5 XML, 5 scaled/JPEG-compressed XML)
    for i in range(1, 16):
        name = f"SYNTH USER {chr(64 + i)}"
        dob = f"{10 + i:02d}/05/199{i % 10}"
        if i <= 5:
            doc_num = f"SYNPT{i:04d}A"
            payload = f"NAME:{name};ID:{doc_num};DOB:{dob}"
            ext, scale, jq = "png", 1.0, 0
            cat = "consistent_plain_qr"
        elif i <= 10:
            doc_num = f"9000000001{i:02d}"
            payload = f'<PrintLetterBarcodeData uid="{doc_num}" name="{name}" dob="{dob}" gender="MALE"/>'
            ext, scale, jq = "png", 1.0, 0
            cat = "consistent_xml_qr"
        else:
            doc_num = f"9000000002{i:02d}"
            payload = f'<PrintLetterBarcodeData uid="{doc_num}" name="{name}" dob="{dob}" gender="FEMALE"/>'
            ext, scale, jq = "jpg", 0.65, 78
            cat = "consistent_compressed_qr"

        img_bytes = _render_qr_card(payload, [name, doc_num, dob], scale=scale, jpeg_quality=jq)
        path = os.path.join(out_dir, f"qr_consistent_{i:02d}.{ext}")
        with open(path, "wb") as f:
            f.write(img_bytes)

        records.append(
            {
                "sample_id": f"qr_consistent_{i:02d}",
                "file_path": to_repo_relative_posix(path),
                "category": cat,
                "has_qr": True,
                "is_tampered": False,
                "ocr_fields": {"document_number": doc_num, "name": name, "dob": dob},
                "expected_consistency_status": "CONSISTENT",
            }
        )

    # 2. Tampered / mismatched QR payloads (15: 5 doc_num, 5 name, 5 dob mismatch)
    for i in range(1, 16):
        vis_name = f"VALID HOLDER {chr(64 + i)}"
        vis_dob = f"{10 + i:02d}/08/199{i % 10}"
        vis_num = f"9000000003{i:02d}"

        if i <= 5:
            qr_num = f"9999000003{i:02d}"
            payload = f'<PrintLetterBarcodeData uid="{qr_num}" name="{vis_name}" dob="{vis_dob}" gender="MALE"/>'
            cat = "tampered_id_mismatch"
        elif i <= 10:
            payload = f'<PrintLetterBarcodeData uid="{vis_num}" name="ALTERED PERSON {i}" dob="{vis_dob}" gender="MALE"/>'
            cat = "tampered_name_mismatch"
        else:
            payload = f'<PrintLetterBarcodeData uid="{vis_num}" name="{vis_name}" dob="01/01/1970" gender="FEMALE"/>'
            cat = "tampered_dob_mismatch"

        img_bytes = _render_qr_card(payload, [vis_name, vis_num, vis_dob])
        path = os.path.join(out_dir, f"qr_tampered_{i:02d}.png")
        with open(path, "wb") as f:
            f.write(img_bytes)

        records.append(
            {
                "sample_id": f"qr_tampered_{i:02d}",
                "file_path": to_repo_relative_posix(path),
                "category": cat,
                "has_qr": True,
                "is_tampered": True,
                "ocr_fields": {"document_number": vis_num, "name": vis_name, "dob": vis_dob},
                "expected_consistency_status": "INCONSISTENT",
            }
        )

    # 3. Negative samples with no QR code (10)
    for i in range(1, 11):
        img = Image.new("RGB", (400, 240), (245, 245, 245))
        draw = ImageDraw.Draw(img)
        draw.text((24, 50), f"NO QR DOCUMENT {i}", fill=(20, 20, 20))
        draw.text((24, 95), f"REF SYNPT{i:04d}Z", fill=(20, 20, 20))
        path = os.path.join(out_dir, f"qr_absent_{i:02d}.png")
        img.save(path, format="PNG")
        records.append(
            {
                "sample_id": f"qr_absent_{i:02d}",
                "file_path": to_repo_relative_posix(path),
                "category": "no_qr",
                "has_qr": False,
                "is_tampered": False,
                "ocr_fields": {"document_number": f"SYNPT{i:04d}Z", "name": f"NO QR USER {i}", "dob": "01/01/1990"},
                "expected_consistency_status": "NOT_PRESENT",
            }
        )

    return {
        "dataset": "qr_verification",
        "generated_binary_directory": to_repo_relative_posix(out_dir),
        "binary_files_committed": False,
        "total": len(records),
        "records": records,
    }


def _mutate_digit(ch: str) -> str:
    return "9" if ch != "9" else "1"


def generate_mrz_dataset() -> Dict[str, Any]:
    """Generates 60 synthetic ICAO 9303 MRZ samples across TD1, TD2, TD3 using test issuer UTO."""
    records: List[Dict[str, Any]] = []

    for fmt, count in (("TD1", 20), ("TD2", 20), ("TD3", 20)):
        half = count // 2
        for i in range(1, count + 1):
            doc_num = f"UT{i:07d}"
            dob = f"{80 + (i % 19):02d}0{(i % 9) + 1}{10 + (i % 18):02d}"
            exp = f"{28 + (i % 8):02d}0{(i % 9) + 1}{10 + (i % 15):02d}"
            doc_chk = str(mrz_service.compute_check_digit(doc_num))
            dob_chk = str(mrz_service.compute_check_digit(dob))
            exp_chk = str(mrz_service.compute_check_digit(exp))
            surname = f"TESTSUR{i:02d}"
            given = f"SYNTH{chr(64 + i)}"
            is_tampered = i > half

            if is_tampered:
                mod_kind = (i - half) % 3
                if mod_kind == 1:
                    doc_num_used = _mutate_digit(doc_num[0]) + doc_num[1:]
                    dob_used, exp_used = dob, exp
                    tamper_type = "altered_doc_num_stale_checksum"
                elif mod_kind == 2:
                    doc_num_used = doc_num
                    dob_used = dob[:-1] + _mutate_digit(dob[-1])
                    exp_used = exp
                    tamper_type = "altered_dob_stale_checksum"
                else:
                    doc_num_used, dob_used = doc_num, dob
                    exp_used = exp[:-1] + _mutate_digit(exp[-1])
                    tamper_type = "altered_expiry_stale_checksum"
            else:
                doc_num_used, dob_used, exp_used = doc_num, dob, exp
                tamper_type = "valid"

            if fmt == "TD1":
                l1 = f"IDUTO{doc_num_used}{doc_chk}".ljust(30, "<")
                l2 = f"{dob_used}{dob_chk}M{exp_used}{exp_chk}UTO".ljust(30, "<")
                l3 = f"{surname}<<{given}".ljust(30, "<")
                raw = f"{l1}\n{l2}\n{l3}"
                exp_format = "ICAO_9303_TD1_ID"
            elif fmt == "TD2":
                l1 = f"I<UTO{surname}<<{given}".ljust(36, "<")
                l2 = f"{doc_num_used}{doc_chk}UTO{dob_used}{dob_chk}F{exp_used}{exp_chk}".ljust(36, "<")
                raw = f"{l1}\n{l2}"
                exp_format = "ICAO_9303_TD2"
            else:
                l1 = f"P<UTO{surname}<<{given}".ljust(44, "<")
                l2 = f"{doc_num_used}{doc_chk}UTO{dob_used}{dob_chk}M{exp_used}{exp_chk}".ljust(44, "<")
                raw = f"{l1}\n{l2}"
                exp_format = "ICAO_9303_TD3_PASSPORT"

            records.append(
                {
                    "sample_id": f"mrz_{fmt.lower()}_{i:02d}",
                    "format": fmt,
                    "expected_format": exp_format,
                    "is_tampered": is_tampered,
                    "category": tamper_type,
                    "mrz_text": raw,
                    "ocr_fields": {"document_number": doc_num},
                    "expected_name": f"{given} {surname}",
                    "expected_document_number": doc_num_used,
                }
            )

    return {"dataset": "mrz_validation", "total": len(records), "records": records}


def _make_textured_base(rng: np.random.Generator, h: int = 320, w: int = 480) -> np.ndarray:
    y_grad = np.linspace(140, 215, h, dtype=np.float32)[:, None]
    x_grad = np.linspace(180, 235, w, dtype=np.float32)[None, :]
    base = np.stack(
        [
            0.5 * y_grad + 0.5 * x_grad,
            0.4 * y_grad + 0.6 * x_grad - 10,
            0.6 * y_grad + 0.4 * x_grad - 15,
        ],
        axis=2,
    )
    noise = rng.normal(0, 3.0, (h, w, 3))
    img = np.clip(base + noise, 0, 255).astype(np.uint8)
    cv2.rectangle(img, (25, 25), (w - 25, h - 25), (60, 70, 90), 2)
    cv2.putText(img, "SYNTHETIC CARD SURFACE", (40, 65), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (30, 35, 50), 2)
    return img


def generate_image_forensics_datasets(base_dir: str, seed: int = 42) -> Dict[str, Any]:
    rng = np.random.default_rng(seed)
    py_rng = random.Random(seed)

    # --- Dataset 4: ELA (25 authentic vs 25 manipulated) ---
    ela_dir = os.path.join(base_dir, "ela_images")
    os.makedirs(ela_dir, exist_ok=True)
    ela_records: List[Dict[str, Any]] = []
    for i in range(1, 26):
        img = _make_textured_base(rng)
        cv2.putText(img, f"AUTH ID {i:02d}", (45, 130), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (25, 25, 40), 2)
        path = os.path.join(ela_dir, f"ela_auth_{i:02d}.jpg")
        cv2.imwrite(path, img, [cv2.IMWRITE_JPEG_QUALITY, int(py_rng.choice([88, 90, 92, 95]))])
        ela_records.append(
            {"sample_id": f"ela_auth_{i:02d}", "file_path": to_repo_relative_posix(path), "is_manipulated": False, "category": "authentic_jpeg"}
        )

    for i in range(1, 26):
        base = _make_textured_base(rng)
        cv2.putText(base, f"ORIG REF {i:02d}", (45, 120), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (25, 25, 40), 2)
        ok, enc = cv2.imencode(".jpg", base, [cv2.IMWRITE_JPEG_QUALITY, 60])
        assert ok
        recompressed = cv2.imdecode(enc, cv2.IMREAD_COLOR)
        # Splice high-contrast altered text + sharp uncompressed patch simulating local edit
        cv2.rectangle(recompressed, (120, 150), (380, 245), (250, 245, 240), -1)
        cv2.putText(recompressed, f"EDITED {i:02d}", (135, 210), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (5, 5, 180), 3)
        patch = rng.integers(0, 255, (70, 90, 3), dtype=np.uint8)
        recompressed[40:110, 340:430] = patch
        path = os.path.join(ela_dir, f"ela_tampered_{i:02d}.png")
        cv2.imwrite(path, recompressed)
        ela_records.append(
            {"sample_id": f"ela_tampered_{i:02d}", "file_path": to_repo_relative_posix(path), "is_manipulated": True, "category": "spliced_local_patch"}
        )

    # --- Dataset 5: Noise Inconsistency (20 uniform vs 20 disparate noise splice) ---
    noise_dir = os.path.join(base_dir, "noise_images")
    os.makedirs(noise_dir, exist_ok=True)
    noise_records: List[Dict[str, Any]] = []
    for i in range(1, 21):
        sigma = float(py_rng.uniform(3.0, 7.0))
        base = np.ones((320, 480, 3), dtype=np.float32) * 160.0 + rng.normal(0, sigma, (320, 480, 3))
        path = os.path.join(noise_dir, f"noise_auth_{i:02d}.png")
        cv2.imwrite(path, np.clip(base, 0, 255).astype(np.uint8))
        noise_records.append(
            {"sample_id": f"noise_auth_{i:02d}", "file_path": to_repo_relative_posix(path), "is_manipulated": False, "category": "uniform_noise"}
        )

    for i in range(1, 21):
        base = np.ones((320, 480, 3), dtype=np.float32) * 160.0 + rng.normal(0, 2.5, (320, 480, 3))
        noisy_patch = np.ones((160, 192, 3), dtype=np.float32) * 160.0 + rng.normal(0, 26.0, (160, 192, 3))
        base[64:224, 96:288] = noisy_patch
        path = os.path.join(noise_dir, f"noise_tampered_{i:02d}.png")
        cv2.imwrite(path, np.clip(base, 0, 255).astype(np.uint8))
        noise_records.append(
            {"sample_id": f"noise_tampered_{i:02d}", "file_path": to_repo_relative_posix(path), "is_manipulated": True, "category": "disparate_noise_patch"}
        )

    # --- Dataset 6: ORB Copy-Move (20 authentic non-cloned vs 20 cloned) ---
    cm_dir = os.path.join(base_dir, "copymove_images")
    os.makedirs(cm_dir, exist_ok=True)
    cm_records: List[Dict[str, Any]] = []

    def _draw_unique_pattern(img_arr: np.ndarray, seed_offset: int) -> None:
        local_rng = random.Random(1000 + seed_offset)
        for _ in range(45):
            cx, cy = local_rng.randint(25, 455), local_rng.randint(25, 295)
            r = local_rng.randint(8, 22)
            col = (local_rng.randint(20, 220), local_rng.randint(20, 220), local_rng.randint(20, 220))
            pts = np.array(
                [
                    [cx, cy - r],
                    [cx + r, cy + r // 2],
                    [cx - r, cy + r // 2],
                ],
                dtype=np.int32,
            )
            cv2.fillPoly(img_arr, [pts], col)

    for i in range(1, 21):
        img = np.ones((320, 480, 3), dtype=np.uint8) * 235
        _draw_unique_pattern(img, i)
        if i > 15:
            # Hard authentic control: structured card text without copied regions
            cv2.putText(img, "HEADER BLOCK LINE", (40, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (15, 15, 15), 2)
        path = os.path.join(cm_dir, f"cm_auth_{i:02d}.png")
        cv2.imwrite(path, img)
        cm_records.append(
            {"sample_id": f"cm_auth_{i:02d}", "file_path": to_repo_relative_posix(path), "is_cloned": False, "category": "distinct_features"}
        )

    for i in range(1, 21):
        img = np.ones((320, 480, 3), dtype=np.uint8) * 235
        _draw_unique_pattern(img, 500 + i)
        # Copy-move 110x110 rich feature patch well beyond >45px spatial separation threshold
        src_patch = img[30:140, 30:140].copy()
        img[170:280, 310:420] = src_patch
        path = os.path.join(cm_dir, f"cm_cloned_{i:02d}.png")
        cv2.imwrite(path, img)
        cm_records.append(
            {"sample_id": f"cm_cloned_{i:02d}", "file_path": to_repo_relative_posix(path), "is_cloned": True, "category": "cloned_patch"}
        )

    return {
        "ela_forensics": {
            "dataset": "ela_forensics",
            "generated_binary_directory": to_repo_relative_posix(ela_dir),
            "binary_files_committed": False,
            "total": len(ela_records),
            "records": ela_records,
        },
        "noise_forensics": {
            "dataset": "noise_forensics",
            "generated_binary_directory": to_repo_relative_posix(noise_dir),
            "binary_files_committed": False,
            "total": len(noise_records),
            "records": noise_records,
        },
        "copy_move_forensics": {
            "dataset": "copy_move_forensics",
            "generated_binary_directory": to_repo_relative_posix(cm_dir),
            "binary_files_committed": False,
            "total": len(cm_records),
            "records": cm_records,
        },
    }


def generate_cross_document_dataset() -> Dict[str, Any]:
    records: List[Dict[str, Any]] = []

    # 20 consistent pairs (10 exact, 10 Indian initial/spacing variants)
    for i in range(1, 11):
        dob = f"{10 + i:02d}/0{(i % 9) + 1}/199{i % 10}"
        name = f"APPLICANT ALPHA {chr(64 + i)}"
        records.append(
            {
                "sample_id": f"xdoc_exact_{i:02d}",
                "category": "exact_match",
                "is_mismatch": False,
                "docs": [
                    {"extracted_text": "PAN CARD", "structured_fields": {"name": name, "dob": dob, "document_type_hint": "TAX_IDENTITY_PAN", "document_number": f"SYNP{i:04d}A"}},
                    {"extracted_text": "PASSPORT", "structured_fields": {"name": name, "dob": dob, "document_type_hint": "PASSPORT", "document_number": f"T{1000000 + i}"}},
                ],
            }
        )

    variant_names = [
        ("ARJUN KUMAR B S", "Arjun B.S."),
        ("PRIYA NAIR M K", "Priya M.K."),
        ("VIKRAM RAO T", "Vikram T."),
        ("ANANYA DEVI R", "Ananya R."),
        ("ROHAN SHARMA K P", "Rohan K.P."),
        ("MEERA MENON S", "Meera S."),
        ("KARTHIK RAJAN V", "Karthik V."),
        ("DIVYA IYER N", "Divya N."),
        ("SIDDHARTH PATEL R", "Siddharth R."),
        ("KAVYA VERMA P S", "Kavya P.S."),
    ]
    for i, (n1, n2) in enumerate(variant_names, start=1):
        dob = f"{10 + i:02d}/0{(i % 9) + 1}/199{i % 10}"
        records.append(
            {
                "sample_id": f"xdoc_initial_variant_{i:02d}",
                "category": "initial_variant_match",
                "is_mismatch": False,
                "docs": [
                    {"extracted_text": "DOC1", "structured_fields": {"name": n1, "dob": dob, "document_type_hint": "TAX_IDENTITY_PAN", "document_number": f"SYNV{i:04d}B"}},
                    {"extracted_text": "DOC2", "structured_fields": {"name": n2, "dob": dob, "document_type_hint": "NATIONAL_ID_AADHAAR", "document_number": f"9000 0000 1{i:03d}"}},
                ],
            }
        )

    # 20 contradictory pairs (7 name mismatch, 7 dob mismatch, 6 same-type ID mismatch)
    for i in range(1, 8):
        dob = f"{10 + i:02d}/04/199{i}"
        records.append(
            {
                "sample_id": f"xdoc_name_mismatch_{i:02d}",
                "category": "name_mismatch",
                "is_mismatch": True,
                "docs": [
                    {"extracted_text": "DOC1", "structured_fields": {"name": f"SYNTHETIC PERSON {i}", "dob": dob, "document_type_hint": "TAX_IDENTITY_PAN", "document_number": f"SYNM{i:04d}C"}},
                    {"extracted_text": "DOC2", "structured_fields": {"name": f"UNRELATED INDIVIDUAL {i + 20}", "dob": dob, "document_type_hint": "PASSPORT", "document_number": f"T{2000000 + i}"}},
                ],
            }
        )

    for i in range(1, 8):
        name = f"CONFLICT SUBJECT {chr(64 + i)}"
        records.append(
            {
                "sample_id": f"xdoc_dob_mismatch_{i:02d}",
                "category": "dob_mismatch",
                "is_mismatch": True,
                "docs": [
                    {"extracted_text": "DOC1", "structured_fields": {"name": name, "dob": f"12/05/198{i}", "document_type_hint": "TAX_IDENTITY_PAN", "document_number": f"SYND{i:04d}D"}},
                    {"extracted_text": "DOC2", "structured_fields": {"name": name, "dob": f"20/09/199{i}", "document_type_hint": "PASSPORT", "document_number": f"T{3000000 + i}"}},
                ],
            }
        )

    for i in range(1, 7):
        name = f"DUPLICATE ID CASE {chr(64 + i)}"
        dob = f"15/06/199{i}"
        records.append(
            {
                "sample_id": f"xdoc_same_type_id_mismatch_{i:02d}",
                "category": "same_type_id_conflict",
                "is_mismatch": True,
                "docs": [
                    {"extracted_text": "DOC1", "structured_fields": {"name": name, "dob": dob, "document_type_hint": "TAX_IDENTITY_PAN", "document_number": f"SYNA{i:04d}E"}},
                    {"extracted_text": "DOC2", "structured_fields": {"name": name, "dob": dob, "document_type_hint": "TAX_IDENTITY_PAN", "document_number": f"SYNB{i + 10:04d}F"}},
                ],
            }
        )

    return {"dataset": "cross_document", "total": len(records), "records": records}


def generate_risk_engine_dataset() -> Dict[str, Any]:
    """Generates 40 deterministic multi-pillar Risk Engine scenarios (20 clean vs 20 anomalous)."""
    records: List[Dict[str, Any]] = []

    # 20 clean / legitimate scenarios
    for i in range(1, 21):
        is_single = i > 12
        records.append(
            {
                "sample_id": f"risk_clean_{i:02d}",
                "category": "clean_single_doc" if is_single else "clean_multi_doc",
                "is_fraudulent": False,
                "forensics_results": [
                    {
                        "ela_score": 4.5 + (i % 4),
                        "ela_anomaly_detected": "NORMAL_AUTHENTIC",
                        "noise_variance": 1.8,
                        "noise_status": "UNIFORM_NOISE_FLOOR",
                        "copy_move_clones_found": 0,
                    }
                ],
                "ocr_results": [
                    {
                        "ocr_confidence": 92.0 - (i % 5),
                        "engine_used": "PYPDF_NATIVE_STREAM",
                        "structured_fields": {"name": f"SYNTH USER {i}", "document_number": f"SYNP{i:04d}A"},
                    }
                ],
                "face_analysis": (
                    {"match_status": "SINGLE_FACE_ISOLATED", "confidence": 85.0}
                    if is_single
                    else {"match_status": "MATCH", "similarity_score": 88.0, "confidence": 88.0}
                ),
                "qr_mrz_analysis": (
                    {"qr_analysis": {"consistency_status": "NOT_PRESENT"}, "mrz_analysis": {"mrz_detected": False, "checksum_valid": None}}
                    if is_single
                    else {"qr_analysis": {"consistency_status": "CONSISTENT"}, "mrz_analysis": {"mrz_detected": True, "checksum_valid": True}}
                ),
                "cross_doc_analysis": (
                    {"cross_check_status": "SINGLE_DOCUMENT_ONLY", "discrepancies": []}
                    if is_single
                    else {"cross_check_status": "CONSISTENT_MATCH", "discrepancies": []}
                ),
                "synthetic_analysis": {"synthetic_risk": "LOW_SYNTHETIC_RISK", "confidence": 82.0},
            }
        )

    # 10 multi-pillar severe fraud scenarios
    for i in range(1, 11):
        records.append(
            {
                "sample_id": f"risk_multi_fraud_{i:02d}",
                "category": "multi_pillar_fraud",
                "is_fraudulent": True,
                "forensics_results": [
                    {
                        "ela_score": 38.0 + i,
                        "ela_anomaly_detected": "ANOMALOUS_TAMPERING_INDICATOR",
                        "noise_variance": 14.0,
                        "noise_status": "HIGH_NOISE_INCONSISTENCY",
                        "copy_move_clones_found": 3,
                    }
                ],
                "ocr_results": [
                    {"ocr_confidence": 40.0, "engine_used": "TESSERACT_OCR", "structured_fields": {}}
                ],
                "face_analysis": {"match_status": "NO_MATCH", "similarity_score": 24.0, "confidence": 76.0},
                "qr_mrz_analysis": {
                    "qr_analysis": {"consistency_status": "INCONSISTENT"},
                    "mrz_analysis": {"mrz_detected": True, "checksum_valid": False},
                },
                "cross_doc_analysis": {"cross_check_status": "MISMATCH_DETECTED", "discrepancies": ["ID mismatch"]},
                "synthetic_analysis": {"synthetic_risk": "HIGH_SYNTHETIC_RISK", "confidence": 78.0},
            }
        )

    # 10 single/dual-pillar anomaly stress scenarios (detects linear weight dilution!)
    stress_specs = [
        ("tampered_ela_clones_clean_biometric", {"ela_anomaly_detected": "ANOMALOUS_TAMPERING_INDICATOR", "noise_status": "HIGH_NOISE_INCONSISTENCY", "copy_move_clones_found": 4}, {"match_status": "MATCH", "similarity_score": 86.0}, {"qr_analysis": {"consistency_status": "NOT_PRESENT"}, "mrz_analysis": {"mrz_detected": False}}, {"cross_check_status": "SINGLE_DOCUMENT_ONLY", "discrepancies": []}),
        ("qr_inconsistent_clean_pixels", {"ela_anomaly_detected": "NORMAL_AUTHENTIC", "noise_status": "UNIFORM_NOISE_FLOOR", "copy_move_clones_found": 0}, {"match_status": "MATCH", "similarity_score": 85.0}, {"qr_analysis": {"consistency_status": "INCONSISTENT"}, "mrz_analysis": {"mrz_detected": False}}, {"cross_check_status": "SINGLE_DOCUMENT_ONLY", "discrepancies": []}),
        ("mrz_forged_clean_pixels", {"ela_anomaly_detected": "NORMAL_AUTHENTIC", "noise_status": "UNIFORM_NOISE_FLOOR", "copy_move_clones_found": 0}, {"match_status": "SINGLE_FACE_ISOLATED"}, {"qr_analysis": {"consistency_status": "NOT_PRESENT"}, "mrz_analysis": {"mrz_detected": True, "checksum_valid": False}}, {"cross_check_status": "SINGLE_DOCUMENT_ONLY", "discrepancies": []}),
        ("biometric_mismatch_only", {"ela_anomaly_detected": "NORMAL_AUTHENTIC", "noise_status": "UNIFORM_NOISE_FLOOR", "copy_move_clones_found": 0}, {"match_status": "NO_MATCH", "similarity_score": 18.0}, {"qr_analysis": {"consistency_status": "CONSISTENT"}, "mrz_analysis": {"mrz_detected": True, "checksum_valid": True}}, {"cross_check_status": "CONSISTENT_MATCH", "discrepancies": []}),
        ("cross_doc_mismatch_only", {"ela_anomaly_detected": "NORMAL_AUTHENTIC", "noise_status": "UNIFORM_NOISE_FLOOR", "copy_move_clones_found": 0}, {"match_status": "MATCH", "similarity_score": 84.0}, {"qr_analysis": {"consistency_status": "CONSISTENT"}, "mrz_analysis": {"mrz_detected": False}}, {"cross_check_status": "MISMATCH_DETECTED", "discrepancies": ["DOB mismatch"]}),
    ]
    for rep in range(2):
        for idx, (cat, f_spec, face_spec, qr_spec, cross_spec) in enumerate(stress_specs, start=1):
            records.append(
                {
                    "sample_id": f"risk_stress_{rep + 1}_{idx:02d}_{cat}",
                    "category": f"single_pillar_stress_{cat}",
                    "is_fraudulent": True,
                    "forensics_results": [{"ela_score": 30.0 if f_spec["copy_move_clones_found"] else 5.0, "noise_variance": 11.0 if f_spec["noise_status"] != "UNIFORM_NOISE_FLOOR" else 2.0, **f_spec}],
                    "ocr_results": [{"ocr_confidence": 90.0, "engine_used": "PYPDF_NATIVE_STREAM", "structured_fields": {"name": "SYNTH STRESS", "document_number": "SYNS0001Z"}}],
                    "face_analysis": {**face_spec, "confidence": 80.0},
                    "qr_mrz_analysis": qr_spec,
                    "cross_doc_analysis": cross_spec,
                    "synthetic_analysis": {"synthetic_risk": "LOW_SYNTHETIC_RISK", "confidence": 82.0},
                }
            )

    return {"dataset": "risk_engine", "total": len(records), "records": records}


def generate_all_datasets(base_dir: str = DATASETS_DIR) -> Dict[str, Any]:
    os.makedirs(base_dir, exist_ok=True)
    ocr_ds = generate_ocr_pdf_dataset(base_dir)
    qr_ds = generate_qr_dataset(base_dir)
    mrz_ds = generate_mrz_dataset()
    forensics_ds = generate_image_forensics_datasets(base_dir)
    xdoc_ds = generate_cross_document_dataset()
    risk_ds = generate_risk_engine_dataset()

    generated_binary_dirs = [
        to_repo_relative_posix(os.path.join(base_dir, sub))
        for sub in ("ocr_pdfs", "qr_cards", "ela_images", "noise_images", "copymove_images")
    ]
    bundle = {
        "generator_seed": 42,
        "artifact_policy": {
            "binary_files_committed": False,
            "generated_datasets_root": to_repo_relative_posix(base_dir),
            "generated_binary_directories": generated_binary_dirs,
            "regeneration_command": "python backend/evaluation/run_baseline_evaluation.py",
            "note": (
                "Each file_path is a portable repository-relative POSIX path pointing to a locally generated "
                "synthetic artifact produced deterministically from generator_seed=42. Binary files under "
                "generated_binary_directories are excluded from Git tracking and regenerated locally when running evaluation."
            ),
        },
        "datasets": {
            "ocr_pdf": ocr_ds,
            "qr_verification": qr_ds,
            "mrz_validation": mrz_ds,
            **forensics_ds,
            "cross_document": xdoc_ds,
            "risk_engine": risk_ds,
        },
    }
    manifest_path = os.path.join(base_dir, "manifest.json")
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(bundle, f, indent=2)
    return bundle
