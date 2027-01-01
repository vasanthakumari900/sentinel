"use client";

import * as THREE from "three";

export interface FacilityMaterialSet {
  floorAlbedo: THREE.CanvasTexture;
  floorBump: THREE.CanvasTexture;
  floorMat: THREE.MeshPhysicalMaterial;
  titaniumMat: THREE.MeshPhysicalMaterial;
  obsidianMetalMat: THREE.MeshPhysicalMaterial;
  brassMat: THREE.MeshPhysicalMaterial;
  glassWallMat: THREE.MeshPhysicalMaterial;
  dispose: () => void;
}

/**
 * Generates high-craft procedural brushed-obsidian floor tile textures with precision seams
 * so the facility ground plane catches studio light realistically instead of reading as a flat void.
 */
function makeArchitecturalFloorTextures(): {
  albedo: THREE.CanvasTexture;
  bump: THREE.CanvasTexture;
} {
  const size = 512;
  const c = document.createElement("canvas");
  c.width = size;
  c.height = size;
  const ctx = c.getContext("2d");

  const bc = document.createElement("canvas");
  bc.width = size;
  bc.height = size;
  const bctx = bc.getContext("2d");

  if (ctx && bctx) {
    ctx.fillStyle = "#060D19";
    ctx.fillRect(0, 0, size, size);

    bctx.fillStyle = "#d4d4d4";
    bctx.fillRect(0, 0, size, size);

    // Subtle matte brushed architectural grain
    for (let y = 0; y < size; y += 3) {
      const a = 0.008 + ((Math.sin(y * 1.4) + 1) * 0.006);
      ctx.fillStyle = `rgba(148, 175, 208, ${a})`;
      ctx.fillRect(0, y, size, 1);
    }

    // Precision architectural slab seams (4x4 slabs)
    const step = size / 4;
    ctx.strokeStyle = "#03060d";
    ctx.lineWidth = 3;
    bctx.strokeStyle = "#262626";
    bctx.lineWidth = 4;

    for (let i = 0; i <= 4; i++) {
      const p = i * step;
      ctx.beginPath();
      ctx.moveTo(p, 0);
      ctx.lineTo(p, size);
      ctx.stroke();
      ctx.beginPath();
      ctx.moveTo(0, p);
      ctx.lineTo(size, p);
      ctx.stroke();

      bctx.beginPath();
      bctx.moveTo(p, 0);
      bctx.lineTo(p, size);
      bctx.stroke();
      bctx.beginPath();
      bctx.moveTo(0, p);
      bctx.lineTo(size, p);
      bctx.stroke();
    }

    // Restrained architectural anchor ticks
    ctx.strokeStyle = "rgba(214, 179, 106, 0.08)";
    ctx.lineWidth = 1.5;
    for (let gx = 0; gx < 4; gx++) {
      for (let gy = 0; gy < 4; gy++) {
        const px = gx * step;
        const py = gy * step;
        ctx.beginPath();
        ctx.moveTo(px + 8, py + 4);
        ctx.lineTo(px + 16, py + 4);
        ctx.moveTo(px + 4, py + 8);
        ctx.lineTo(px + 4, py + 16);
        ctx.stroke();
      }
    }
  }

  const albedo = new THREE.CanvasTexture(c);
  albedo.colorSpace = THREE.SRGBColorSpace;
  albedo.wrapS = THREE.RepeatWrapping;
  albedo.wrapT = THREE.RepeatWrapping;
  albedo.repeat.set(9, 9);
  albedo.anisotropy = 4;

  const bump = new THREE.CanvasTexture(bc);
  bump.wrapS = THREE.RepeatWrapping;
  bump.wrapT = THREE.RepeatWrapping;
  bump.repeat.set(9, 9);

  return { albedo, bump };
}

export function createFacilityMaterialSet(): FacilityMaterialSet {
  const { albedo, bump } = makeArchitecturalFloorTextures();

  const floorMat = new THREE.MeshPhysicalMaterial({
    color: 0x091322,
    map: albedo,
    bumpMap: bump,
    bumpScale: 0.028,
    metalness: 0.34,
    roughness: 0.56,
    clearcoat: 0.12,
    clearcoatRoughness: 0.45,
    envMapIntensity: 0.82,
  });

  const titaniumMat = new THREE.MeshPhysicalMaterial({
    color: 0x1a283a,
    metalness: 0.72,
    roughness: 0.36,
    clearcoat: 0.18,
    envMapIntensity: 1.0,
  });

  const obsidianMetalMat = new THREE.MeshPhysicalMaterial({
    color: 0x0a1320,
    metalness: 0.52,
    roughness: 0.38,
    clearcoat: 0.25,
    envMapIntensity: 0.95,
  });

  const brassMat = new THREE.MeshPhysicalMaterial({
    color: 0xd6b36a,
    metalness: 0.86,
    roughness: 0.3,
    clearcoat: 0.15,
    envMapIntensity: 1.2,
  });

  const glassWallMat = new THREE.MeshPhysicalMaterial({
    color: 0x0d2138,
    emissive: 0x041222,
    emissiveIntensity: 0.06,
    metalness: 0.12,
    roughness: 0.18,
    transparent: true,
    opacity: 0.18,
    depthWrite: false,
    side: THREE.DoubleSide,
  });

  return {
    floorAlbedo: albedo,
    floorBump: bump,
    floorMat,
    titaniumMat,
    obsidianMetalMat,
    brassMat,
    glassWallMat,
    dispose: () => {
      albedo.dispose();
      bump.dispose();
      floorMat.dispose();
      titaniumMat.dispose();
      obsidianMetalMat.dispose();
      brassMat.dispose();
      glassWallMat.dispose();
    },
  };
}

/**
 * Creates a smooth vertical gradient architectural dome so the facility always reads as a vast vaulted interior.
 */
export function createArchitecturalDome(): THREE.Mesh {
  const c = document.createElement("canvas");
  c.width = 4;
  c.height = 256;
  const ctx = c.getContext("2d");
  if (ctx) {
    const g = ctx.createLinearGradient(0, 0, 0, 256);
    g.addColorStop(0.0, "#02060e");
    g.addColorStop(0.32, "#061224");
    g.addColorStop(0.52, "#0c203a");
    g.addColorStop(0.64, "#071326");
    g.addColorStop(1.0, "#030711");
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, 4, 256);
  }
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  const dome = new THREE.Mesh(
    new THREE.SphereGeometry(58, 28, 20),
    new THREE.MeshBasicMaterial({ map: tex, side: THREE.BackSide, depthWrite: false })
  );
  return dome;
}

/**
 * High-DPI holographic console screen texture containing ONLY real application labels & numbers.
 */
export function createHolographicScreenTexture(
  kicker: string,
  headline: string,
  metric: string,
  accentHex: string
): THREE.CanvasTexture {
  const w = 512;
  const h = 256;
  const c = document.createElement("canvas");
  c.width = w;
  c.height = h;
  const ctx = c.getContext("2d");
  if (ctx) {
    const g = ctx.createLinearGradient(0, 0, w, h);
    g.addColorStop(0, "rgba(7, 13, 25, 0.98)");
    g.addColorStop(1, "rgba(4, 8, 18, 0.98)");
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, w, h);

    // Restrained architectural hairline frame & top accent rule
    ctx.strokeStyle = "rgba(148, 163, 184, 0.28)";
    ctx.lineWidth = 2;
    ctx.strokeRect(4, 4, w - 8, h - 8);

    ctx.fillStyle = accentHex;
    ctx.fillRect(4, 4, w - 8, 6);

    ctx.fillStyle = accentHex;
    ctx.font = "600 20px 'JetBrains Mono', monospace";
    ctx.fillText(kicker.toUpperCase().slice(0, 26), 28, 52, w - 56);

    ctx.fillStyle = "rgba(148, 163, 184, 0.18)";
    ctx.fillRect(28, 68, w - 56, 1.5);

    ctx.fillStyle = "#F5F7FA";
    ctx.font = "700 34px 'Space Grotesk', sans-serif";
    ctx.fillText(headline.slice(0, 32), 28, 128, w - 56);

    ctx.fillStyle = "#CBD5E1";
    ctx.font = "600 26px 'JetBrains Mono', monospace";
    ctx.fillText(metric.slice(0, 36), 28, 198, w - 56);
  }
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  tex.needsUpdate = true;
  return tex;
}

/**
 * Multi-row architectural executive briefing wall texture for real live telemetry panels.
 */
export function createArchitecturalBoardTexture(
  kicker: string,
  title: string,
  rows: Array<{ label: string; value: string; accent?: string }>,
  accentHex: string
): THREE.CanvasTexture {
  const w = 512;
  const h = 340;
  const c = document.createElement("canvas");
  c.width = w;
  c.height = h;
  const ctx = c.getContext("2d");
  if (ctx) {
    ctx.fillStyle = "#070D19";
    ctx.fillRect(0, 0, w, h);

    ctx.strokeStyle = "rgba(148, 163, 184, 0.28)";
    ctx.lineWidth = 2;
    ctx.strokeRect(4, 4, w - 8, h - 8);

    ctx.fillStyle = accentHex;
    ctx.fillRect(4, 4, w - 8, 6);

    ctx.fillStyle = accentHex;
    ctx.font = "600 17px 'JetBrains Mono', monospace";
    ctx.fillText(kicker.toUpperCase().slice(0, 30), 26, 40, w - 52);

    ctx.fillStyle = "#F5F7FA";
    ctx.font = "700 28px 'Space Grotesk', sans-serif";
    ctx.fillText(title.slice(0, 28), 26, 78, w - 52);

    ctx.fillStyle = "rgba(148, 163, 184, 0.22)";
    ctx.fillRect(26, 94, w - 52, 1.5);

    rows.slice(0, 5).forEach((row, idx) => {
      const y = 132 + idx * 40;
      ctx.fillStyle = "#9AA9BA";
      ctx.font = "500 18px 'JetBrains Mono', monospace";
      ctx.textAlign = "left";
      ctx.fillText(row.label.slice(0, 20), 26, y, 270);

      ctx.fillStyle = row.accent || "#F5F7FA";
      ctx.font = "700 20px 'JetBrains Mono', monospace";
      ctx.textAlign = "right";
      ctx.fillText(row.value.slice(0, 18), w - 26, y, 210);
      ctx.textAlign = "left";

      if (idx < Math.min(rows.length, 5) - 1) {
        ctx.fillStyle = "rgba(148, 163, 184, 0.1)";
        ctx.fillRect(26, y + 13, w - 52, 1);
      }
    });
  }
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  tex.needsUpdate = true;
  return tex;
}

/**
 * High-DPI evidence blade texture used directly on every /history and /audit 3D blade
 * so panels display REAL identifiers, titles/actions, timestamps, status bars, and classifications.
 */
export function createTimelineBladeTexture(
  id: string,
  title: string,
  meta: string,
  statusLabel: string,
  accentHex: string
): THREE.CanvasTexture {
  const w = 384;
  const h = 448;
  const c = document.createElement("canvas");
  c.width = w;
  c.height = h;
  const ctx = c.getContext("2d");
  if (ctx) {
    const g = ctx.createLinearGradient(0, 0, w, h);
    g.addColorStop(0, "rgba(10, 24, 46, 0.97)");
    g.addColorStop(1, "rgba(4, 11, 22, 0.96)");
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, w, h);

    // Subtle horizontal architectural scanlines
    ctx.fillStyle = "rgba(255,255,255,0.025)";
    for (let y = 0; y < h; y += 8) ctx.fillRect(0, y, w, 1);

    // Border & status header strip
    ctx.strokeStyle = accentHex;
    ctx.lineWidth = 4;
    ctx.strokeRect(8, 8, w - 16, h - 16);
    ctx.fillStyle = accentHex;
    ctx.fillRect(8, 8, w - 16, 18);

    // Status pill
    ctx.fillStyle = "rgba(4, 10, 22, 0.85)";
    ctx.fillRect(24, 48, Math.min(w - 48, 220), 34);
    ctx.strokeStyle = accentHex;
    ctx.lineWidth = 2;
    ctx.strokeRect(24, 48, Math.min(w - 48, 220), 34);
    ctx.fillStyle = accentHex;
    ctx.font = "700 17px 'JetBrains Mono', monospace";
    ctx.fillText((statusLabel || "RECORDED").toUpperCase().slice(0, 18), 36, 71, 196);

    // Case ID or Audit Sequence
    ctx.fillStyle = "#F5F7FA";
    ctx.font = "700 32px 'JetBrains Mono', monospace";
    ctx.fillText((id || "-").slice(0, 16), 24, 140, w - 48);

    // Divider line
    ctx.fillStyle = "rgba(148, 163, 184, 0.25)";
    ctx.fillRect(24, 164, w - 48, 2);

    // Wrapped title / action lines
    ctx.fillStyle = "#E2E8F0";
    ctx.font = "600 22px 'Space Grotesk', sans-serif";
    const words = (title || "Untitled").split(/\s+/);
    let line = "";
    let ly = 212;
    for (const word of words) {
      const test = line ? `${line} ${word}` : word;
      if (ctx.measureText(test).width > w - 48) {
        ctx.fillText(line, 24, ly, w - 48);
        line = word;
        ly += 30;
        if (ly > 305) break;
      } else {
        line = test;
      }
    }
    if (line && ly <= 310) ctx.fillText(line, 24, ly, w - 48);

    // Bottom metadata box (timestamp + classification)
    ctx.fillStyle = "rgba(7, 17, 31, 0.9)";
    ctx.fillRect(24, 344, w - 48, 76);
    ctx.strokeStyle = "rgba(148, 163, 184, 0.28)";
    ctx.lineWidth = 1.5;
    ctx.strokeRect(24, 344, w - 48, 76);
    ctx.fillStyle = "#9AA9BA";
    ctx.font = "500 17px 'JetBrains Mono', monospace";
    ctx.fillText((meta || "VERIFIED RECORD").slice(0, 30), 36, 376, w - 72);
    ctx.fillStyle = accentHex;
    ctx.font = "600 15px 'JetBrains Mono', monospace";
    ctx.fillText("CLICK TO INSPECT", 36, 404, w - 72);
  }
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  return tex;
}

/**
 * High-DPI compact label plate texture used cleanly above architectural monoliths or pylons.
 */
export function createPlateLabelTexture(
  title: string,
  sub: string,
  accentHex: string
): THREE.CanvasTexture {
  const c = document.createElement("canvas");
  c.width = 384;
  c.height = 84;
  const ctx = c.getContext("2d");
  if (ctx) {
    ctx.fillStyle = "rgba(4, 10, 22, 0.92)";
    ctx.strokeStyle = accentHex;
    ctx.lineWidth = 2.5;
    ctx.beginPath();
    ctx.roundRect(6, 6, 372, 72, 10);
    ctx.fill();
    ctx.stroke();

    ctx.fillStyle = "#F5F7FA";
    ctx.font = "700 22px 'JetBrains Mono', monospace";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(title.slice(0, 26), 192, sub ? 32 : 42, 344);

    if (sub) {
      ctx.fillStyle = accentHex;
      ctx.font = "600 16px 'JetBrains Mono', monospace";
      ctx.fillText(sub.slice(0, 34), 192, 58, 344);
    }
  }
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  return tex;
}

/**
 * Builds a stepped architectural circular dais with embedded illuminated ring seam.
 */
export function createCircularDais(
  radius: number,
  mats: FacilityMaterialSet,
  accentNum: number
): THREE.Group {
  const g = new THREE.Group();
  const base = new THREE.Mesh(
    new THREE.CylinderGeometry(radius, radius + 0.45, 0.24, 48),
    mats.obsidianMetalMat
  );
  base.position.y = 0.12;
  g.add(base);

  const deck = new THREE.Mesh(
    new THREE.CylinderGeometry(radius - 0.18, radius - 0.08, 0.12, 48),
    mats.titaniumMat
  );
  deck.position.y = 0.28;
  g.add(deck);

  const rim = new THREE.Mesh(
    new THREE.TorusGeometry(radius - 0.12, 0.018, 10, 80),
    new THREE.MeshBasicMaterial({ color: accentNum, transparent: true, opacity: 0.34 })
  );
  rim.rotation.x = Math.PI / 2;
  rim.position.y = 0.34;
  g.add(rim);

  const outerRim = new THREE.Mesh(
    new THREE.TorusGeometry(radius + 0.42, 0.016, 8, 80),
    new THREE.MeshBasicMaterial({ color: 0xd6b36a, transparent: true, opacity: 0.24 })
  );
  outerRim.rotation.x = Math.PI / 2;
  outerRim.position.y = 0.03;
  g.add(outerRim);

  return g;
}

/**
 * Builds an architectural structural rib pylon rising from the perimeter floor to the ceiling gantry ring.
 */
export function createStructuralPylon(
  height: number,
  mats: FacilityMaterialSet,
  accentNum: number
): THREE.Group {
  const g = new THREE.Group();

  const plinth = new THREE.Mesh(new THREE.BoxGeometry(0.95, 0.45, 0.7), mats.obsidianMetalMat);
  plinth.position.y = 0.22;
  g.add(plinth);

  const column = new THREE.Mesh(new THREE.BoxGeometry(0.52, height, 0.44), mats.titaniumMat);
  column.position.y = height / 2 + 0.4;
  g.add(column);

  const rib = new THREE.Mesh(new THREE.BoxGeometry(0.14, height - 0.3, 0.56), mats.obsidianMetalMat);
  rib.position.set(0, height / 2 + 0.4, 0.08);
  g.add(rib);

  const lightSlit = new THREE.Mesh(
    new THREE.BoxGeometry(0.04, height * 0.65, 0.05),
    new THREE.MeshBasicMaterial({ color: accentNum, transparent: true, opacity: 0.26 })
  );
  lightSlit.position.set(0, height * 0.52 + 0.3, 0.36);
  g.add(lightSlit);

  return g;
}

/**
 * Shared architectural rotunda shell around every room: brushed tiled floor, curved glass balustrades,
 * 12 tapered structural pylons, and concentric suspended ceiling gantry rings.
 */
export function createFacilityRotunda(
  radius: number,
  mats: FacilityMaterialSet,
  accentNum: number
): THREE.Group {
  const root = new THREE.Group();

  // Grounded tiled floor
  const floor = new THREE.Mesh(new THREE.CircleGeometry(radius + 14, 64), mats.floorMat);
  floor.rotation.x = -Math.PI / 2;
  floor.position.y = 0;
  root.add(floor);

  // Restrained brass & accent floor guide rings
  for (const [r, col, op] of [
    [radius * 0.36, 0xd6b36a, 0.16],
    [radius * 0.68, accentNum, 0.14],
    [radius * 0.96, accentNum, 0.2],
  ] as Array<[number, number, number]>) {
    const ring = new THREE.Mesh(
      new THREE.TorusGeometry(r, 0.02, 8, 96),
      new THREE.MeshBasicMaterial({ color: col, transparent: true, opacity: op })
    );
    ring.rotation.x = Math.PI / 2;
    ring.position.y = 0.015;
    root.add(ring);
  }

  // Perimeter structural pylons + smoked-glass bays (rotated 15° so no pylon sits directly on the ±Z camera axis)
  const bayCount = 12;
  for (let i = 0; i < bayCount; i++) {
    const ang = (i / bayCount) * Math.PI * 2 + Math.PI / bayCount;
    const pylon = createStructuralPylon(8.2, mats, accentNum);
    pylon.position.set(Math.cos(ang) * radius, 0, Math.sin(ang) * radius);
    pylon.rotation.y = -ang - Math.PI / 2;
    root.add(pylon);

    // Smoked glass curtain fin between pylons
    const midAng = ang + Math.PI / bayCount;
    const panelWidth = (2 * Math.PI * radius) / bayCount - 0.9;
    const glass = new THREE.Mesh(new THREE.PlaneGeometry(panelWidth, 5.2), mats.glassWallMat);
    glass.position.set(Math.cos(midAng) * (radius - 0.12), 2.8, Math.sin(midAng) * (radius - 0.12));
    glass.lookAt(0, 2.8, 0);
    root.add(glass);

    // Brass top cap rail
    const rail = new THREE.Mesh(new THREE.BoxGeometry(panelWidth + 0.1, 0.09, 0.12), mats.brassMat);
    rail.position.set(Math.cos(midAng) * (radius - 0.1), 5.42, Math.sin(midAng) * (radius - 0.1));
    rail.lookAt(0, 5.42, 0);
    root.add(rail);

    // Architectural wall louver ribs for depth and light relief
    for (const ly of [1.25, 2.55, 3.85]) {
      const louver = new THREE.Mesh(
        new THREE.BoxGeometry(panelWidth - 0.35, 0.055, 0.14),
        mats.titaniumMat
      );
      louver.position.set(Math.cos(midAng) * (radius - 0.04), ly, Math.sin(midAng) * (radius - 0.04));
      louver.lookAt(0, ly, 0);
      root.add(louver);
    }

    // Ceiling radial truss strut connecting perimeter gantry to inner halo
    const innerX = Math.cos(ang) * (radius * 0.48);
    const innerZ = Math.sin(ang) * (radius * 0.48);
    const outerX = Math.cos(ang) * radius;
    const outerZ = Math.sin(ang) * radius;
    const trussLen = Math.hypot(outerX - innerX, outerZ - innerZ);
    const truss = new THREE.Mesh(new THREE.BoxGeometry(0.14, 0.18, trussLen), mats.titaniumMat);
    truss.position.set((innerX + outerX) / 2, 7.9, (innerZ + outerZ) / 2);
    truss.lookAt(0, 7.9, 0);
    root.add(truss);
  }

  // Overhead concentric gantry rings
  const gantryOuter = new THREE.Mesh(
    new THREE.TorusGeometry(radius, 0.24, 12, 96),
    mats.titaniumMat
  );
  gantryOuter.rotation.x = Math.PI / 2;
  gantryOuter.position.y = 8.4;
  root.add(gantryOuter);

  const gantryLight = new THREE.Mesh(
    new THREE.TorusGeometry(radius - 0.16, 0.032, 8, 96),
    new THREE.MeshBasicMaterial({ color: accentNum, transparent: true, opacity: 0.3 })
  );
  gantryLight.rotation.x = Math.PI / 2;
  gantryLight.position.y = 8.15;
  root.add(gantryLight);

  const gantryInner = new THREE.Mesh(
    new THREE.TorusGeometry(radius * 0.48, 0.12, 10, 80),
    mats.obsidianMetalMat
  );
  gantryInner.rotation.x = Math.PI / 2;
  gantryInner.position.y = 7.45;
  root.add(gantryInner);

  const haloBrass = new THREE.Mesh(
    new THREE.TorusGeometry(radius * 0.48 - 0.08, 0.028, 8, 80),
    mats.brassMat
  );
  haloBrass.rotation.x = Math.PI / 2;
  haloBrass.position.y = 7.32;
  root.add(haloBrass);

  return root;
}

/**
 * Multi-part architectural console station used in the Central Command Centre and Settings Operations Core.
 */
export function createConsoleStation(opts: {
  id: string;
  kicker: string;
  title: string;
  metric: string;
  accentHex: string;
  accentNum: number;
  mats: FacilityMaterialSet;
}): {
  group: THREE.Group;
  hitTarget: THREE.Object3D;
  beaconRing: THREE.Mesh;
  screenMesh: THREE.Mesh;
} {
  const { id, kicker, title, metric, accentHex, accentNum, mats } = opts;
  const group = new THREE.Group();

  // Floor circular anchor pad
  const pad = new THREE.Mesh(new THREE.CylinderGeometry(0.92, 1.08, 0.14, 24), mats.obsidianMetalMat);
  pad.position.y = 0.07;
  group.add(pad);

  const beaconRing = new THREE.Mesh(
    new THREE.TorusGeometry(0.98, 0.022, 8, 40),
    new THREE.MeshBasicMaterial({ color: accentNum, transparent: true, opacity: 0.24 })
  );
  beaconRing.rotation.x = Math.PI / 2;
  beaconRing.position.y = 0.15;
  group.add(beaconRing);

  // Angled architectural pedestal spine
  const spine = new THREE.Mesh(new THREE.BoxGeometry(0.68, 1.12, 0.34), mats.titaniumMat);
  spine.position.set(0, 0.68, 0.08);
  spine.rotation.x = -0.14;
  group.add(spine);

  // Console keyboard/deck slab
  const deck = new THREE.Mesh(new THREE.BoxGeometry(1.18, 0.1, 0.62), mats.obsidianMetalMat);
  deck.position.set(0, 1.05, 0.32);
  deck.rotation.x = 0.34;
  group.add(deck);

  const deckTrim = new THREE.Mesh(new THREE.BoxGeometry(1.22, 0.03, 0.06), mats.brassMat);
  deckTrim.position.set(0, 1.14, 0.02);
  group.add(deckTrim);

  // Vertical glass display stanchion & high-DPI holographic screen (solid metallic back so zero mirror text!)
  const backing = new THREE.Mesh(
    new THREE.BoxGeometry(2.02, 1.04, 0.06),
    mats.obsidianMetalMat
  );
  backing.position.set(0, 1.98, -0.075);
  group.add(backing);

  const screenTex = createHolographicScreenTexture(kicker, title, metric, accentHex);
  const screenMesh = new THREE.Mesh(
    new THREE.PlaneGeometry(1.92, 0.96),
    new THREE.MeshBasicMaterial({ map: screenTex, transparent: true, side: THREE.FrontSide })
  );
  screenMesh.position.set(0, 1.98, -0.038);
  screenMesh.userData = { pickId: id };
  group.add(screenMesh);

  const tmpBezelGeo = new THREE.PlaneGeometry(1.98, 1.02);
  const bezelGeo = new THREE.EdgesGeometry(tmpBezelGeo);
  tmpBezelGeo.dispose();
  const bezel = new THREE.LineSegments(
    bezelGeo,
    new THREE.LineBasicMaterial({ color: accentNum, transparent: true, opacity: 0.36 })
  );
  bezel.position.copy(screenMesh.position);
  group.add(bezel);

  // Clean invisible pick box around whole console for easy mouse/touch raycasting
  const hitTarget = new THREE.Mesh(
    new THREE.BoxGeometry(2.15, 2.55, 1.1),
    new THREE.MeshBasicMaterial({ visible: false })
  );
  hitTarget.position.set(0, 1.32, 0.08);
  hitTarget.userData = { pickId: id };
  group.add(hitTarget);

  return { group, hitTarget, beaconRing, screenMesh };
}
