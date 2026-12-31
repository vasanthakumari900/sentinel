import test from "node:test";
import assert from "node:assert/strict";
import { mergeRoomSlice } from "./roomSliceMerge";

interface MockTrustNode {
  key: string;
  label: string;
  status: string;
  scoreText: string;
}

interface MockForensicsSlice {
  mode: "methodology" | "case";
  caseId?: string | null;
  explodeFactor?: number;
  viewTab?: "layers" | "trust";
  layers?: Array<{ id: string; imageUrl?: string | null }>;
  trustNodes?: MockTrustNode[];
  trustScoreLabel?: string;
}

const SAMPLE_TRUST_NODES: MockTrustNode[] = [
  { key: "DOCUMENT_INTEGRITY", label: "Document Integrity", status: "VERIFIED", scoreText: "15.0 / 15" },
  { key: "DOCUMENT_STRUCTURE", label: "Document Structure", status: "INCONCLUSIVE", scoreText: "5.0 / 15" },
  { key: "IDENTITY_CONSISTENCY", label: "Identity Consistency", status: "NOT_APPLICABLE", scoreText: "0.0 / 15" },
  { key: "CRYPTOGRAPHIC_VERIFICATION", label: "Cryptographic Verification", status: "NOT_AVAILABLE", scoreText: "0.0 / 15" },
  { key: "IMAGE_FORENSICS", label: "Image Forensics", status: "VERIFIED", scoreText: "3.8 / 10" },
  { key: "BIOMETRIC_VERIFICATION", label: "Biometric Verification", status: "NOT_APPLICABLE", scoreText: "0.0 / 10" },
  { key: "EXTERNAL_VERIFICATION", label: "External Verification", status: "NOT_AVAILABLE", scoreText: "0.0 / 20" },
];

test("functional updater preserves trustNodes and trustScoreLabel during async blob updates", () => {
  let forensics: MockForensicsSlice | undefined;

  // 1. TrustAssessmentPanel resolves first
  forensics = mergeRoomSlice("forensics", forensics, (prev) => ({
    ...(prev?.mode === "case" && prev.caseId === "CAS-SYNTH-1" ? prev : {}),
    mode: "case",
    caseId: "CAS-SYNTH-1",
    trustNodes: SAMPLE_TRUST_NODES,
    trustScoreLabel: "SCORE 23.8 / 100",
  }));

  // 2. Repeated out-of-order original -> preprocessed -> ELA updates arrive from page.tsx
  for (const imageUrl of ["blob:orig-1", "blob:pre-1", "blob:ela-1"]) {
    forensics = mergeRoomSlice("forensics", forensics, (prev) => ({
      ...(prev?.mode === "case" && prev.caseId === "CAS-SYNTH-1" ? prev : {}),
      mode: "case",
      caseId: "CAS-SYNTH-1",
      explodeFactor: 1.2,
      viewTab: "trust",
      layers: [{ id: "layer-original", imageUrl }],
    }));
  }

  assert.equal(forensics?.trustNodes?.length, 7);
  assert.equal(forensics?.trustScoreLabel, "SCORE 23.8 / 100");
  assert.equal(forensics?.viewTab, "trust");
  assert.equal(forensics?.explodeFactor, 1.2);
  assert.equal(forensics?.layers?.[0]?.imageUrl, "blob:ela-1");
});

test("trust arriving after blob layers preserves existing layers, viewTab, and explodeFactor", () => {
  let slice: MockForensicsSlice | undefined = {
    mode: "case",
    caseId: "CAS-SYNTH-2",
    explodeFactor: 1.5,
    viewTab: "trust",
    layers: [{ id: "layer-ela", imageUrl: "blob:ela-2" }],
  };

  slice = mergeRoomSlice("forensics", slice, {
    mode: "case",
    caseId: "CAS-SYNTH-2",
    trustNodes: SAMPLE_TRUST_NODES,
    trustScoreLabel: "SCORE 23.8 / 100",
  });

  assert.equal(slice?.layers?.[0]?.imageUrl, "blob:ela-2");
  assert.equal(slice?.explodeFactor, 1.5);
  assert.equal(slice?.viewTab, "trust");
  assert.equal(slice?.trustNodes?.length, 7);
  assert.equal(slice?.trustScoreLabel, "SCORE 23.8 / 100");
});

test("direct same-case object update shallow-merges without erasing trust metadata", () => {
  const prev: MockForensicsSlice = {
    mode: "case",
    caseId: "CAS-SYNTH-3",
    trustNodes: SAMPLE_TRUST_NODES,
    trustScoreLabel: "SCORE 14.4 / 100",
  };

  const next = mergeRoomSlice("forensics", prev, {
    mode: "case",
    caseId: "CAS-SYNTH-3",
    viewTab: "trust",
  });

  assert.equal(next?.trustNodes?.length, 7);
  assert.equal(next?.trustScoreLabel, "SCORE 14.4 / 100");
  assert.equal(next?.viewTab, "trust");
});

test("switching cases or entering methodology mode clears prior case trust data", () => {
  const caseA: MockForensicsSlice = {
    mode: "case",
    caseId: "CAS-A",
    trustNodes: SAMPLE_TRUST_NODES,
    trustScoreLabel: "SCORE 23.8 / 100",
    layers: [],
  };

  const caseB = mergeRoomSlice("forensics", caseA, {
    mode: "case",
    caseId: "CAS-B",
    viewTab: "layers",
  });
  assert.equal(caseB?.caseId, "CAS-B");
  assert.equal(caseB?.trustNodes, undefined);
  assert.equal(caseB?.trustScoreLabel, undefined);

  const meth = mergeRoomSlice("forensics", caseA, { mode: "methodology" });
  assert.equal(meth?.mode, "methodology");
  assert.equal(meth?.caseId, undefined);
  assert.equal(meth?.trustNodes, undefined);
});

test("non-forensics room slices shallow-merge and preserve explicit null clears", () => {
  const prev = {
    previewUrl: "blob:preview" as string | null,
    filename: "card.png",
    stageCode: "UPLOAD",
    isProcessing: false,
  };

  const cleared = mergeRoomSlice("screening", prev, {
    previewUrl: null,
    filename: "card.png",
    stageCode: "IDLE",
    isProcessing: false,
  });

  assert.equal(cleared.previewUrl, null);
  assert.equal(cleared.filename, "card.png");
  assert.equal(cleared.stageCode, "IDLE");
});
