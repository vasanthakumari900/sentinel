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
    ctx.fillStyle = "#081220";
    ctx.fillRect(0, 0, size, size);

    bctx.fillStyle = "#d0d0d0";
    bctx.fillRect(0, 0, size, size);

    // Subtle brushed directional grain
    for (let y = 0; y < size; y += 2) {
      const a = 0.015 + ((Math.sin(y * 1.7) + 1) * 0.012);
      ctx.fillStyle = `rgba(148, 197, 255, ${a})`;
      ctx.fillRect(0, y, size, 1);
    }

    // Precision architectural slab seams (4x4 slabs)
    const step = size / 4;
    ctx.strokeStyle = "#03070e";
    ctx.lineWidth = 4;
    bctx.strokeStyle = "#181818";
    bctx.lineWidth = 5;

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

    // Subtle corner brass/cyan anchor ticks
    ctx.strokeStyle = "rgba(34, 211, 238, 0.22)";
    ctx.lineWidth = 2;
    for (let gx = 0; gx < 4; gx++) {
      for (let gy = 0; gy < 4; gy++) {
        const px = gx * step;
        const py = gy * step;
        ctx.beginPath();
        ctx.moveTo(px + 8, py + 4);
        ctx.lineTo(px + 18, py + 4);
        ctx.moveTo(px + 4, py + 8);
        ctx.lineTo(px + 4, py + 18);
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
    color: 0x0b1729,
    map: albedo,
    bumpMap: bump,
    bumpScale: 0.035,
    metalness: 0.58,
    roughness: 0.34,
    clearcoat: 0.35,
    clearcoatRoughness: 0.28,
    envMapIntensity: 1.15,
  });

  const titaniumMat = new THREE.MeshPhysicalMaterial({
    color: 0x16263c,
    metalness: 0.84,
    roughness: 0.28,
    clearcoat: 0.45,
    envMapIntensity: 1.35,
  });

  const obsidianMetalMat = new THREE.MeshPhysicalMaterial({
    color: 0x08111f,
    metalness: 0.72,
    roughness: 0.22,
    clearcoat: 0.72,
    envMapIntensity: 1.3,
  });

  const brassMat = new THREE.MeshPhysicalMaterial({
    color: 0xd6b36a,
    metalness: 0.9,
    roughness: 0.24,
    clearcoat: 0.3,
    envMapIntensity: 1.55,
  });

  const glassWallMat = new THREE.MeshPhysicalMaterial({
    color: 0x0f2542,
    emissive: 0x07263d,
    emissiveIntensity: 0.22,
    metalness: 0.15,
    roughness: 0.12,
    transparent: true,
    opacity: 0.22,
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
    g.addColorStop(0, "rgba(7, 19, 36, 0.96)");
    g.addColorStop(1, "rgba(3, 10, 22, 0.94)");
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, w, h);

    // Subtle scanline rules
    ctx.fillStyle = "rgba(255,255,255,0.025)";
    for (let y = 0; y < h; y += 6) {
      ctx.fillRect(0, y, w, 1);
    }

    // Crisp outer frame + top accent bar
    ctx.strokeStyle = accentHex;
    ctx.lineWidth = 4;
    ctx.strokeRect(8, 8, w - 16, h - 16);

    ctx.fillStyle = accentHex;
    ctx.fillRect(8, 8, w - 16, 10);

    // Corner ticks
    ctx.fillStyle = accentHex;
    ctx.fillRect(28, 42, 34, 4);

    ctx.fillStyle = accentHex;
    ctx.font = "700 22px 'JetBrains Mono', monospace";
    ctx.fillText(kicker.toUpperCase().slice(0, 24), 74, 52, w - 102);

    ctx.fillStyle = "#F5F7FA";
    ctx.font = "700 34px 'Space Grotesk', sans-serif";
    ctx.fillText(headline.slice(0, 32), 28, 126, w - 56);

    ctx.fillStyle = "#CBD5E1";
    ctx.font = "600 28px 'JetBrains Mono', monospace";
    ctx.fillText(metric.slice(0, 36), 28, 198, w - 56);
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
    new THREE.TorusGeometry(radius - 0.12, 0.025, 10, 80),
    new THREE.MeshBasicMaterial({ color: accentNum, transparent: true, opacity: 0.78 })
  );
  rim.rotation.x = Math.PI / 2;
  rim.position.y = 0.34;
  g.add(rim);

  const outerRim = new THREE.Mesh(
    new THREE.TorusGeometry(radius + 0.42, 0.02, 8, 80),
    new THREE.MeshBasicMaterial({ color: 0xd6b36a, transparent: true, opacity: 0.45 })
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
    new THREE.BoxGeometry(0.05, height * 0.72, 0.06),
    new THREE.MeshBasicMaterial({ color: accentNum, transparent: true, opacity: 0.62 })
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

  // Subtle brass & accent floor compass rings
  for (const [r, col, op] of [
    [radius * 0.36, 0xd6b36a, 0.32],
    [radius * 0.68, accentNum, 0.28],
    [radius * 0.96, accentNum, 0.42],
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
    new THREE.TorusGeometry(radius - 0.16, 0.045, 8, 96),
    new THREE.MeshBasicMaterial({ color: accentNum, transparent: true, opacity: 0.72 })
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
    new THREE.TorusGeometry(0.98, 0.032, 8, 40),
    new THREE.MeshBasicMaterial({ color: accentNum, transparent: true, opacity: 0.45 })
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
    new THREE.LineBasicMaterial({ color: accentNum, transparent: true, opacity: 0.72 })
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
