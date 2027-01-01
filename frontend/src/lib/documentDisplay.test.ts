import test from "node:test";
import assert from "node:assert/strict";
import { formatCompactFileSize, formatFilenameSummary, getActiveDocuments } from "./documentDisplay";
import type { DocumentItem } from "./types";

function makeDoc(id: string, filename: string, isDeleted = false): DocumentItem {
  return {
    document_id: id,
    case_id: "CAS-TEST",
    original_filename: filename,
    mime_type: "image/png",
    file_size: 2048,
    sha256_hash: "a".repeat(64),
    doc_type: "AADHAAR",
    processing_status: "UPLOADED",
    upload_timestamp: "2027-01-01T00:00:00Z",
    is_deleted: isDeleted,
  };
}

test("handles empty and legacy cases safely", () => {
  assert.deepEqual(formatFilenameSummary(undefined), {
    primary: "No document attached",
    extraCount: 0,
    count: 0,
    fullTitle: "No document attached",
    isLegacyEmpty: true,
  });
  const emptyArr = formatFilenameSummary([]);
  assert.equal(emptyArr.count, 0);
  assert.equal(emptyArr.isLegacyEmpty, true);
});

test("returns original filename for single and multi-document cases", () => {
  const single = formatFilenameSummary([makeDoc("1", "Aadhaar_Applicant_001.pdf")]);
  assert.equal(single.primary, "Aadhaar_Applicant_001.pdf");
  assert.equal(single.extraCount, 0);
  assert.equal(single.count, 1);

  const multi = formatFilenameSummary([
    makeDoc("1", "Aadhaar_Applicant_001.pdf"),
    makeDoc("2", "Passport_BioPage.png"),
    makeDoc("3", "Removed_File.png", true),
  ]);
  assert.equal(getActiveDocuments([makeDoc("1", "a.png"), makeDoc("2", "b.png", true)]).length, 1);
  assert.equal(multi.primary, "Aadhaar_Applicant_001.pdf");
  assert.equal(multi.extraCount, 1);
  assert.equal(multi.count, 2);
  assert.equal(multi.fullTitle, "Aadhaar_Applicant_001.pdf, Passport_BioPage.png");
});

test("formats compact file sizes cleanly", () => {
  assert.equal(formatCompactFileSize(512), "512 B");
  assert.equal(formatCompactFileSize(2048), "2 KB");
  assert.equal(formatCompactFileSize(2 * 1024 * 1024), "2.00 MB");
  assert.equal(formatCompactFileSize(null), "—");
});
