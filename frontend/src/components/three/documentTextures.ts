"use client";

import * as THREE from "three";

function createCanvas(width: number, height: number): [HTMLCanvasElement, CanvasRenderingContext2D] {
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext("2d");
  if (!ctx) {
    throw new Error("2D canvas context unavailable for procedural texture generation.");
  }
  return [canvas, ctx];
}

function finalizeTexture(canvas: HTMLCanvasElement, maxAnisotropy: number, isColor = true): THREE.CanvasTexture {
  const texture = new THREE.CanvasTexture(canvas);
  texture.anisotropy = Math.min(maxAnisotropy, 8);
  texture.colorSpace = isColor ? THREE.SRGBColorSpace : THREE.NoColorSpace;
  texture.minFilter = THREE.LinearMipmapLinearFilter;
  texture.magFilter = THREE.LinearFilter;
  texture.needsUpdate = true;
  return texture;
}

function roundRectPath(
  ctx: CanvasRenderingContext2D,
  x: number,
  y: number,
  w: number,
  h: number,
  r: number
) {
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.lineTo(x + w - r, y);
  ctx.quadraticCurveTo(x + w, y, x + w, y + r);
  ctx.lineTo(x + w, y + h - r);
  ctx.quadraticCurveTo(x + w, y + h, x + w - r, y + h);
  ctx.lineTo(x + r, y + h);
  ctx.quadraticCurveTo(x, y + h, x, y + h - r);
  ctx.lineTo(x, y + r);
  ctx.quadraticCurveTo(x, y, x + r, y);
  ctx.closePath();
}

/**
 * Generates a high-DPI schematic specimen identity document front face.
 * Contains zero real personal data and zero fabricated verification metrics.
 */
export function createIdentityCardTexture(maxAnisotropy = 4): THREE.CanvasTexture {
  const W = 1024;
  const H = 640;
  const [canvas, ctx] = createCanvas(W, H);

  // Base brushed sapphire-slate gradient (high clarity on mobile OLED & dim displays)
  const baseGrad = ctx.createLinearGradient(0, 0, W, H);
  baseGrad.addColorStop(0, "#122640");
  baseGrad.addColorStop(0.45, "#193556");
  baseGrad.addColorStop(1, "#0E2036");
  ctx.fillStyle = baseGrad;
  ctx.fillRect(0, 0, W, H);

  // Crisp cyan & warm gold sheen
  const cyanGlow = ctx.createRadialGradient(W * 0.78, H * 0.22, 20, W * 0.78, H * 0.22, 460);
  cyanGlow.addColorStop(0, "rgba(34, 211, 238, 0.30)");
  cyanGlow.addColorStop(1, "rgba(6, 182, 212, 0)");
  ctx.fillStyle = cyanGlow;
  ctx.fillRect(0, 0, W, H);

  const goldGlow = ctx.createRadialGradient(W * 0.16, H * 0.72, 20, W * 0.16, H * 0.72, 360);
  goldGlow.addColorStop(0, "rgba(240, 217, 163, 0.22)");
  goldGlow.addColorStop(1, "rgba(214, 179, 106, 0)");
  ctx.fillStyle = goldGlow;
  ctx.fillRect(0, 0, W, H);

  // Micro security guilloche sine curves
  ctx.save();
  ctx.lineWidth = 1;
  for (let i = 0; i < 18; i += 1) {
    ctx.strokeStyle = i % 2 === 0 ? "rgba(34, 211, 238, 0.06)" : "rgba(214, 179, 106, 0.05)";
    ctx.beginPath();
    const baseY = 120 + i * 26;
    for (let x = 0; x <= W; x += 24) {
      const y = baseY + Math.sin(x * 0.011 + i * 0.45) * 20 + Math.cos(x * 0.004 - i * 0.3) * 10;
      if (x === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    }
    ctx.stroke();
  }
  ctx.restore();

  // Top header ribbon
  ctx.fillStyle = "rgba(5, 11, 20, 0.55)";
  ctx.fillRect(0, 0, W, 94);
  ctx.strokeStyle = "rgba(214, 179, 106, 0.35)";
  ctx.lineWidth = 1.5;
  ctx.beginPath();
  ctx.moveTo(42, 94);
  ctx.lineTo(W - 42, 94);
  ctx.stroke();

  // Header brand emblem ring
  ctx.strokeStyle = "#D6B36A";
  ctx.lineWidth = 2.5;
  ctx.beginPath();
  ctx.arc(78, 48, 22, 0, Math.PI * 2);
  ctx.stroke();
  ctx.strokeStyle = "#22D3EE";
  ctx.lineWidth = 1.5;
  ctx.beginPath();
  ctx.moveTo(78, 34);
  ctx.lineTo(90, 40);
  ctx.lineTo(88, 54);
  ctx.lineTo(78, 62);
  ctx.lineTo(68, 54);
  ctx.lineTo(66, 40);
  ctx.closePath();
  ctx.stroke();

  ctx.fillStyle = "#F5F7FA";
  ctx.font = "700 24px Inter, system-ui, sans-serif";
  ctx.fillText("SENTINEL ID", 118, 46);
  ctx.fillStyle = "#55D6C2";
  ctx.font = "500 13px 'JetBrains Mono', monospace";
  ctx.fillText("SPECIMEN  •  SCHEMATIC VISUALIZATION", 118, 69);

  // Top right badge
  roundRectPath(ctx, W - 246, 28, 202, 38, 8);
  ctx.fillStyle = "rgba(6, 182, 212, 0.12)";
  ctx.fill();
  ctx.strokeStyle = "rgba(34, 211, 238, 0.45)";
  ctx.lineWidth = 1.2;
  ctx.stroke();
  ctx.fillStyle = "#E0F7FA";
  ctx.font = "600 14px 'JetBrains Mono', monospace";
  ctx.textAlign = "center";
  ctx.fillText("TEMPLATE • NON-LIVE", W - 145, 52);
  ctx.textAlign = "left";

  // Portrait frame (left)
  roundRectPath(ctx, 56, 134, 218, 276, 16);
  ctx.fillStyle = "rgba(10, 20, 34, 0.85)";
  ctx.fill();
  ctx.strokeStyle = "rgba(214, 179, 106, 0.45)";
  ctx.lineWidth = 2;
  ctx.stroke();

  // Neutral geometric portrait silhouette (no real face/person)
  ctx.save();
  roundRectPath(ctx, 56, 134, 218, 276, 16);
  ctx.clip();
  const portGrad = ctx.createLinearGradient(56, 134, 274, 410);
  portGrad.addColorStop(0, "rgba(34, 211, 238, 0.14)");
  portGrad.addColorStop(1, "rgba(59, 130, 246, 0.06)");
  ctx.fillStyle = portGrad;
  ctx.fillRect(56, 134, 218, 276);

  ctx.fillStyle = "rgba(148, 163, 184, 0.30)";
  ctx.beginPath();
  ctx.arc(165, 236, 48, 0, Math.PI * 2);
  ctx.fill();
  ctx.beginPath();
  ctx.ellipse(165, 376, 92, 74, 0, Math.PI, 0, false);
  ctx.fill();

  // Biometric landmark schematic crosshair
  ctx.strokeStyle = "rgba(34, 211, 238, 0.42)";
  ctx.lineWidth = 1;
  ctx.setLineDash([4, 4]);
  ctx.strokeRect(102, 176, 126, 146);
  ctx.setLineDash([]);
  ctx.restore();

  // Corner reticle marks on portrait
  const mark = (x: number, y: number, dx: number, dy: number) => {
    ctx.strokeStyle = "#22D3EE";
    ctx.lineWidth = 2.5;
    ctx.beginPath();
    ctx.moveTo(x + dx * 18, y);
    ctx.lineTo(x, y);
    ctx.lineTo(x, y + dy * 18);
    ctx.stroke();
  };
  mark(64, 142, 1, 1);
  mark(266, 142, -1, 1);
  mark(64, 402, 1, -1);
  mark(266, 402, -1, -1);

  // Chip slot visual halo (3D chip mesh sits over this spot)
  roundRectPath(ctx, 314, 134, 114, 84, 10);
  ctx.fillStyle = "rgba(214, 179, 106, 0.14)";
  ctx.fill();
  ctx.strokeStyle = "rgba(214, 179, 106, 0.65)";
  ctx.lineWidth = 1.6;
  ctx.stroke();

  // Right-side schematic fields
  const fields = [
    { label: "DOCUMENT CLASS", value: "IDENTITY / CREDENTIAL", y: 156, w: 300 },
    { label: "HOLDER NAME", value: "SPECIMEN HOLDER", y: 244, w: 410 },
    { label: "IDENTIFIER PATTERN", value: "XXXX-XXXX-XXXX", y: 318, w: 290 },
    { label: "ISSUER CHANNEL", value: "SYNTAX & INTEGRITY CHECK", y: 392, w: 360 },
  ];

  // Put first field right of chip
  ctx.fillStyle = "#9AA9BA";
  ctx.font = "500 13px 'JetBrains Mono', monospace";
  ctx.fillText(fields[0].label, 456, fields[0].y);
  ctx.fillStyle = "#F5F7FA";
  ctx.font = "600 22px Inter, system-ui, sans-serif";
  ctx.fillText(fields[0].value, 456, fields[0].y + 30);
  ctx.strokeStyle = "rgba(148, 163, 184, 0.22)";
  ctx.lineWidth = 1;
  ctx.beginPath();
  ctx.moveTo(456, fields[0].y + 44);
  ctx.lineTo(790, fields[0].y + 44);
  ctx.stroke();

  for (let i = 1; i < fields.length; i += 1) {
    const f = fields[i];
    ctx.fillStyle = "#9AA9BA";
    ctx.font = "500 12px 'JetBrains Mono', monospace";
    ctx.fillText(f.label, 314, f.y);
    ctx.fillStyle = i === 2 ? "#22D3EE" : "#F5F7FA";
    ctx.font = i === 2 ? "600 22px 'JetBrains Mono', monospace" : "600 21px Inter, system-ui, sans-serif";
    ctx.fillText(f.value, 314, f.y + 28);
    ctx.strokeStyle = "rgba(148, 163, 184, 0.18)";
    ctx.beginPath();
    ctx.moveTo(314, f.y + 40);
    ctx.lineTo(314 + f.w, f.y + 40);
    ctx.stroke();
  }

  // Schematic QR matrix (non-scannable decorative pattern)
  const qx = W - 200;
  const qy = 266;
  const qs = 144;
  roundRectPath(ctx, qx - 10, qy - 10, qs + 20, qs + 20, 12);
  ctx.fillStyle = "rgba(5, 11, 20, 0.85)";
  ctx.fill();
  ctx.strokeStyle = "rgba(34, 211, 238, 0.35)";
  ctx.lineWidth = 1.5;
  ctx.stroke();

  const cell = 12;
  const count = 12;
  for (let r = 0; r < count; r += 1) {
    for (let c = 0; c < count; c += 1) {
      const inFinder =
        (r < 3 && c < 3) || (r < 3 && c >= count - 3) || (r >= count - 3 && c < 3);
      const deterministic = ((r * 7 + c * 13 + r * c) % 11) < 5;
      if (inFinder || deterministic) {
        ctx.fillStyle = inFinder ? "#D6B36A" : "rgba(224, 247, 250, 0.72)";
        ctx.fillRect(qx + c * cell + 1, qy + r * cell + 1, cell - 2, cell - 2);
      }
    }
  }

  // Faint diagonal watermark
  ctx.save();
  ctx.translate(W / 2, H / 2 - 20);
  ctx.rotate(-0.26);
  ctx.fillStyle = "rgba(245, 247, 250, 0.045)";
  ctx.font = "700 54px 'JetBrains Mono', monospace";
  ctx.textAlign = "center";
  ctx.fillText("SPECIMEN SCHEMATIC", 0, 0);
  ctx.restore();

  // MRZ schematic strip at bottom
  ctx.fillStyle = "rgba(4, 9, 18, 0.88)";
  ctx.fillRect(0, 486, W, 154);
  ctx.strokeStyle = "rgba(59, 130, 246, 0.42)";
  ctx.lineWidth = 1.5;
  ctx.beginPath();
  ctx.moveTo(0, 486);
  ctx.lineTo(W, 486);
  ctx.stroke();

  ctx.fillStyle = "rgba(154, 169, 186, 0.82)";
  ctx.font = "600 12px 'JetBrains Mono', monospace";
  ctx.fillText("MACHINE-READABLE ZONE  •  SYNTAX CHECK SCHEMATIC", 56, 514);

  ctx.fillStyle = "rgba(224, 247, 250, 0.82)";
  ctx.font = "500 22px 'JetBrains Mono', monospace";
  ctx.fillText("IDIND<<<<<<SPECIMEN<<<<<<<<<<<<<<<", 56, 558);
  ctx.fillText("0000000X0000000IND<<<<<<<<<<<<<<<4", 56, 594);

  // Inner metallic perimeter hairline
  roundRectPath(ctx, 18, 18, W - 36, H - 36, 26);
  ctx.strokeStyle = "rgba(214, 179, 106, 0.28)";
  ctx.lineWidth = 2;
  ctx.stroke();

  return finalizeTexture(canvas, maxAnisotropy, true);
}

/**
 * Generates a refined dark brushed backplate for the reverse side of the 3D card.
 */
export function createIdentityCardBackTexture(maxAnisotropy = 4): THREE.CanvasTexture {
  const W = 1024;
  const H = 640;
  const [canvas, ctx] = createCanvas(W, H);

  const grad = ctx.createLinearGradient(0, 0, W, H);
  grad.addColorStop(0, "#060D17");
  grad.addColorStop(1, "#0E1A2C");
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, W, H);

  // Magnetic security strip
  ctx.fillStyle = "#040812";
  ctx.fillRect(0, 86, W, 92);
  ctx.strokeStyle = "rgba(214, 179, 106, 0.35)";
  ctx.lineWidth = 1.5;
  ctx.beginPath();
  ctx.moveTo(0, 86);
  ctx.lineTo(W, 86);
  ctx.moveTo(0, 178);
  ctx.lineTo(W, 178);
  ctx.stroke();

  // Hologram seal rings
  ctx.strokeStyle = "rgba(34, 211, 238, 0.35)";
  ctx.lineWidth = 2;
  ctx.beginPath();
  ctx.arc(820, 380, 96, 0, Math.PI * 2);
  ctx.stroke();
  ctx.strokeStyle = "rgba(214, 179, 106, 0.45)";
  ctx.beginPath();
  ctx.arc(820, 380, 68, 0, Math.PI * 2);
  ctx.stroke();

  // Hash-chain schematic text lines
  ctx.fillStyle = "#55D6C2";
  ctx.font = "600 16px 'JetBrains Mono', monospace";
  ctx.fillText("SENTINEL ID  •  EVIDENCE INTEGRITY BACKPLATE", 64, 272);
  ctx.fillStyle = "#9AA9BA";
  ctx.font = "500 15px 'JetBrains Mono', monospace";
  ctx.fillText("SHA-256 INTERNAL CHAIN  •  AES-256-GCM AT REST", 64, 316);
  ctx.fillStyle = "rgba(214, 179, 106, 0.72)";
  ctx.fillText("HMAC-SHA256 AUDIT LOGGING  •  RBAC ENFORCED", 64, 354);
  ctx.fillStyle = "rgba(154, 169, 186, 0.55)";
  ctx.fillText("DIGEST SCHEMA:  [64-HEX INTERNAL BYTE FINGERPRINT]", 64, 412);

  roundRectPath(ctx, 18, 18, W - 36, H - 36, 26);
  ctx.strokeStyle = "rgba(34, 211, 238, 0.25)";
  ctx.lineWidth = 2;
  ctx.stroke();

  return finalizeTexture(canvas, maxAnisotropy, true);
}

/**
 * Transparent holographic layer 02: OCR Extraction Geometry & Bounding Boxes.
 */
export function createOcrOverlayTexture(maxAnisotropy = 4): THREE.CanvasTexture {
  const W = 1024;
  const H = 640;
  const [canvas, ctx] = createCanvas(W, H);
  ctx.clearRect(0, 0, W, H);

  ctx.fillStyle = "rgba(6, 182, 212, 0.045)";
  ctx.fillRect(0, 0, W, H);

  // Subtle scanline grid
  ctx.strokeStyle = "rgba(34, 211, 238, 0.08)";
  ctx.lineWidth = 1;
  for (let x = 64; x < W; x += 64) {
    ctx.beginPath();
    ctx.moveTo(x, 24);
    ctx.lineTo(x, H - 24);
    ctx.stroke();
  }
  for (let y = 64; y < H; y += 64) {
    ctx.beginPath();
    ctx.moveTo(24, y);
    ctx.lineTo(W - 24, y);
    ctx.stroke();
  }

  const drawBox = (
    x: number,
    y: number,
    w: number,
    h: number,
    tag: string,
    color = "#22D3EE",
    tagAlignRight = false
  ) => {
    ctx.fillStyle = "rgba(34, 211, 238, 0.04)";
    ctx.fillRect(x, y, w, h);
    ctx.strokeStyle = color;
    ctx.lineWidth = 2.2;
    ctx.strokeRect(x, y, w, h);

    const tagW = tag.length * 8.2 + 16;
    const tagX = tagAlignRight ? x + w - tagW : x;
    ctx.fillStyle = "rgba(4, 8, 18, 0.92)";
    ctx.fillRect(tagX, y - 19, tagW, 18);
    ctx.fillStyle = color;
    ctx.font = "600 11px 'JetBrains Mono', monospace";
    ctx.fillText(tag, tagX + 7, y - 6);
  };

  drawBox(52, 130, 226, 284, "PORTRAIT_ROI", "#55D6C2");
  drawBox(448, 134, 344, 70, "DOC_CLASS", "#22D3EE", true);
  drawBox(306, 224, 424, 62, "NAME", "#22D3EE", true);
  drawBox(306, 300, 304, 62, "ID_PATTERN", "#22D3EE", true);
  drawBox(306, 374, 374, 62, "ISSUER_HINT", "#22D3EE", true);
  drawBox(48, 526, 820, 82, "MRZ_LINE_1_2", "#60A5FA", true);

  // Right corner label
  ctx.fillStyle = "#22D3EE";
  ctx.font = "700 15px 'JetBrains Mono', monospace";
  ctx.textAlign = "right";
  ctx.fillText("LAYER 02 // OCR GEOMETRY", W - 36, 48);

  return finalizeTexture(canvas, maxAnisotropy, true);
}

/**
 * Transparent holographic layer 03: MRZ / QR Zone & Syntax Validation Schematic.
 */
export function createMrzZoneTexture(maxAnisotropy = 4): THREE.CanvasTexture {
  const W = 1024;
  const H = 640;
  const [canvas, ctx] = createCanvas(W, H);
  ctx.clearRect(0, 0, W, H);

  ctx.fillStyle = "rgba(59, 130, 246, 0.045)";
  ctx.fillRect(0, 0, W, H);

  // Highlight QR zone
  roundRectPath(ctx, 804, 246, 184, 184, 14);
  ctx.fillStyle = "rgba(59, 130, 246, 0.14)";
  ctx.fill();
  ctx.strokeStyle = "#60A5FA";
  ctx.lineWidth = 3;
  ctx.stroke();

  ctx.fillStyle = "#DBEAFE";
  ctx.font = "600 13px 'JetBrains Mono', monospace";
  ctx.fillText("QR MATRIX ROI", 826, 232);

  // Connecting vector trace from QR to MRZ
  ctx.strokeStyle = "rgba(96, 165, 250, 0.65)";
  ctx.lineWidth = 2;
  ctx.setLineDash([6, 6]);
  ctx.beginPath();
  ctx.moveTo(896, 430);
  ctx.lineTo(896, 540);
  ctx.lineTo(860, 540);
  ctx.stroke();
  ctx.setLineDash([]);

  // Highlight MRZ band
  roundRectPath(ctx, 40, 496, 944, 118, 12);
  ctx.fillStyle = "rgba(59, 130, 246, 0.11)";
  ctx.fill();
  ctx.strokeStyle = "#3B82F6";
  ctx.lineWidth = 3;
  ctx.stroke();

  // Check-digit tick indicators
  for (let i = 0; i < 6; i += 1) {
    const cx = 120 + i * 130;
    ctx.strokeStyle = "rgba(34, 211, 238, 0.72)";
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.arc(cx, 514, 7, 0, Math.PI * 2);
    ctx.stroke();
  }

  ctx.fillStyle = "#60A5FA";
  ctx.font = "700 15px 'JetBrains Mono', monospace";
  ctx.textAlign = "right";
  ctx.fillText("LAYER 03 // MRZ & QR SYNTAX", W - 36, 48);

  ctx.textAlign = "left";
  ctx.fillStyle = "rgba(219, 234, 254, 0.85)";
  ctx.font = "500 14px 'JetBrains Mono', monospace";
  ctx.fillText("NON-CRYPTOGRAPHIC CHECK-DIGIT SCHEMATIC", 56, 482);

  return finalizeTexture(canvas, maxAnisotropy, true);
}

/**
 * Transparent holographic layer 04: Cryptographic Integrity & Forensics Mesh.
 */
export function createIntegrityMeshTexture(maxAnisotropy = 4): THREE.CanvasTexture {
  const W = 1024;
  const H = 640;
  const [canvas, ctx] = createCanvas(W, H);
  ctx.clearRect(0, 0, W, H);

  // Subtle hex grid across card
  const hexR = 34;
  const dx = hexR * 1.5;
  const dy = hexR * Math.sqrt(3);
  ctx.strokeStyle = "rgba(214, 179, 106, 0.22)";
  ctx.lineWidth = 1.2;
  for (let col = 0; col * dx < W + hexR; col += 1) {
    for (let row = 0; row * dy < H + hexR; row += 1) {
      const cx = col * dx;
      const cy = row * dy + (col % 2 === 1 ? dy / 2 : 0);
      ctx.beginPath();
      for (let i = 0; i < 6; i += 1) {
        const a = (Math.PI / 3) * i;
        const px = cx + Math.cos(a) * hexR;
        const py = cy + Math.sin(a) * hexR;
        if (i === 0) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      }
      ctx.closePath();
      ctx.stroke();
    }
  }

  // Central integrity shield reticle
  ctx.strokeStyle = "rgba(240, 217, 163, 0.72)";
  ctx.lineWidth = 2.5;
  ctx.beginPath();
  ctx.arc(W / 2, H / 2, 128, 0, Math.PI * 2);
  ctx.stroke();
  ctx.strokeStyle = "rgba(34, 211, 238, 0.65)";
  ctx.lineWidth = 1.8;
  ctx.setLineDash([8, 8]);
  ctx.beginPath();
  ctx.arc(W / 2, H / 2, 152, 0, Math.PI * 2);
  ctx.stroke();
  ctx.setLineDash([]);

  // Corner precision ticks
  roundRectPath(ctx, 24, 24, W - 48, H - 48, 22);
  ctx.strokeStyle = "rgba(214, 179, 106, 0.55)";
  ctx.lineWidth = 2.2;
  ctx.stroke();

  ctx.fillStyle = "#F0D9A3";
  ctx.font = "700 15px 'JetBrains Mono', monospace";
  ctx.textAlign = "right";
  ctx.fillText("LAYER 04 // INTEGRITY & ELA MESH", W - 36, 52);

  return finalizeTexture(canvas, maxAnisotropy, true);
}

/**
 * Soft Gaussian photon sprite for subtle particle networks.
 */
export function createParticleSpriteTexture(): THREE.CanvasTexture {
  const size = 64;
  const [canvas, ctx] = createCanvas(size, size);
  const grad = ctx.createRadialGradient(size / 2, size / 2, 0, size / 2, size / 2, size / 2);
  grad.addColorStop(0, "rgba(255, 255, 255, 1)");
  grad.addColorStop(0.28, "rgba(186, 242, 255, 0.85)");
  grad.addColorStop(0.6, "rgba(34, 211, 238, 0.25)");
  grad.addColorStop(1, "rgba(34, 211, 238, 0)");
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, size, size);
  const texture = new THREE.CanvasTexture(canvas);
  texture.needsUpdate = true;
  return texture;
}

/**
 * Schematic panel texture for each monolith in the 7-stage 3D screening pipeline.
 */
export function createStagePanelTexture(
  stepLabel: string,
  title: string,
  accentHex: string,
  maxAnisotropy = 4
): THREE.CanvasTexture {
  const W = 512;
  const H = 340;
  const [canvas, ctx] = createCanvas(W, H);

  const grad = ctx.createLinearGradient(0, 0, W, H);
  grad.addColorStop(0, "rgba(18, 36, 62, 0.98)");
  grad.addColorStop(1, "rgba(10, 21, 38, 0.98)");
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, W, H);

  // Subtle internal grid
  ctx.strokeStyle = "rgba(148, 163, 184, 0.14)";
  ctx.lineWidth = 1;
  for (let x = 48; x < W; x += 48) {
    ctx.beginPath();
    ctx.moveTo(x, 0);
    ctx.lineTo(x, H);
    ctx.stroke();
  }
  for (let y = 48; y < H; y += 48) {
    ctx.beginPath();
    ctx.moveTo(0, y);
    ctx.lineTo(W, y);
    ctx.stroke();
  }

  // Accent bar at top
  ctx.fillStyle = accentHex;
  ctx.fillRect(0, 0, W, 10);

  // Stage label (larger for crisp mobile readability)
  ctx.fillStyle = accentHex;
  ctx.font = "700 28px 'JetBrains Mono', monospace";
  ctx.fillText(stepLabel, 34, 66);

  // Title (wrap across two lines cleanly)
  ctx.fillStyle = "#F8FAFC";
  ctx.font = "700 42px 'Space Grotesk', Inter, system-ui, sans-serif";
  const words = title.split(" ");
  let line = "";
  let y = 132;
  for (const word of words) {
    const test = line ? `${line} ${word}` : word;
    if (ctx.measureText(test).width > W - 68 && line) {
      ctx.fillText(line, 34, y);
      line = word;
      y += 50;
    } else {
      line = test;
    }
  }
  if (line) ctx.fillText(line, 34, y);

  // Schematic status bars (abstract workflow depiction, never live scores)
  for (let i = 0; i < 3; i += 1) {
    const by = 244 + i * 24;
    ctx.fillStyle = "rgba(148, 163, 184, 0.22)";
    roundRectPath(ctx, 34, by, W - 96, 12, 6);
    ctx.fill();
    ctx.fillStyle = i === 0 ? accentHex : "rgba(226, 232, 240, 0.55)";
    roundRectPath(ctx, 34, by, (W - 96) * (i === 0 ? 0.78 : i === 1 ? 0.58 : 0.4), 12, 6);
    ctx.fill();
  }

  roundRectPath(ctx, 12, 12, W - 24, H - 24, 18);
  ctx.strokeStyle = "rgba(186, 230, 253, 0.34)";
  ctx.lineWidth = 2.5;
  ctx.stroke();

  return finalizeTexture(canvas, maxAnisotropy, true);
}
