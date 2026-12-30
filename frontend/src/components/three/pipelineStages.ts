export interface PipelineStageMeta {
  step: string;
  shortTitle: string;
  title: string;
  accentHex: string;
  accentColor: number;
  summary: string;
  scopeNote: string;
}

export const PIPELINE_STAGES: PipelineStageMeta[] = [
  {
    step: "01",
    shortTitle: "Original Document",
    title: "Original Document",
    accentHex: "#22D3EE",
    accentColor: 0x22d3ee,
    summary:
      "Binary MIME signature checks, size limits, and immutable SHA-256 byte fingerprinting protect intake integrity before processing begins.",
    scopeNote: "Original uploaded bytes are preserved in AES-256-GCM encrypted storage.",
  },
  {
    step: "02",
    shortTitle: "Preprocessing",
    title: "Document Preprocessing",
    accentHex: "#38BDF8",
    accentColor: 0x38bdf8,
    summary:
      "OpenCV boundary detection, four-corner perspective alignment, deskew correction, resolution validation, and blur diagnostics normalize geometry.",
    scopeNote: "Derived images never overwrite the original evidence bytes.",
  },
  {
    step: "03",
    shortTitle: "OCR Extraction",
    title: "OCR Extraction",
    accentHex: "#60A5FA",
    accentColor: 0x60a5fa,
    summary:
      "Structured text extraction isolates names, identifiers, dates, board details, and machine-readable zones with per-field extraction status.",
    scopeNote: "Reports extracted values separately from missing or unread fields.",
  },
  {
    step: "04",
    shortTitle: "Classification",
    title: "Document Classification",
    accentHex: "#818CF8",
    accentColor: 0x818cf8,
    summary:
      "Rule-based classification differentiates Aadhaar, PAN, Passport, Driving Licence, Voter ID / EPIC, and educational marksheets.",
    scopeNote: "Low-margin or ambiguous candidates route explicitly to review.",
  },
  {
    step: "05",
    shortTitle: "Forensic Analysis",
    title: "Forensic Analysis",
    accentHex: "#55D6C2",
    accentColor: 0x55d6c2,
    summary:
      "Error-level analysis, metadata inspection, geometric copy-move diagnostics, and 2D FFT resampling checks surface manipulation indicators.",
    scopeNote: "Heuristic diagnostics are uncalibrated indicators, not conclusive proof.",
  },
  {
    step: "06",
    shortTitle: "Evidence Assessment",
    title: "Evidence Assessment",
    accentHex: "#D6B36A",
    accentColor: 0xd6b36a,
    summary:
      "Deterministic 0–100 non-probabilistic trust assessment separates coverage, technical validity, consistency, and unavailable issuer channels.",
    scopeNote: "High technical scores cannot independently establish issuer authenticity.",
  },
  {
    step: "07",
    shortTitle: "Screening Decision",
    title: "Final Screening Decision",
    accentHex: "#F0D9A3",
    accentColor: 0xf0d9a3,
    summary:
      "Immutable PASS, REVIEW, or FAIL decisions integrate rule explanations, human adjudication, dual-control review, and HMAC-chained audit logs.",
    scopeNote: "Automated outcomes remain preserved alongside human review history.",
  },
];
