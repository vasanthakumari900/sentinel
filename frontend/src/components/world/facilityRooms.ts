"use client";

import * as THREE from "three";
import {
  FacilityMaterialSet,
  createCircularDais,
  createConsoleStation,
  createFacilityRotunda,
  createHolographicScreenTexture,
  createPlateLabelTexture,
  createStructuralPylon,
  createTimelineBladeTexture,
} from "./facilityMaterials";
import { FACILITY_ROOMS, FacilityRoomData, FacilityRoomId } from "./types";

export interface BuiltRoom {
  id: FacilityRoomId;
  group: THREE.Group;
  pickables: THREE.Object3D[];
  cameraPos: THREE.Vector3;
  cameraTarget: THREE.Vector3;
  accentNum: number;
  update: (
    t: number,
    animate: boolean,
    selectedId: string | null,
    hoveredId: string | null,
    data: FacilityRoomData
  ) => void;
  dispose?: () => void;
}

function addFloorConduit(
  parent: THREE.Object3D,
  from: THREE.Vector3,
  to: THREE.Vector3,
  colorNum: number,
  opacity = 0.55
) {
  const geo = new THREE.BufferGeometry().setFromPoints([
    new THREE.Vector3(from.x, 0.045, from.z),
    new THREE.Vector3(to.x, 0.045, to.z),
  ]);
  parent.add(
    new THREE.Line(geo, new THREE.LineBasicMaterial({ color: colorNum, transparent: true, opacity }))
  );
}

function stampMeta(
  obj: THREE.Object3D,
  pickId: string,
  tooltipTitle: string,
  tooltipSub: string,
  focusTarget: THREE.Vector3,
  focusOffset?: THREE.Vector3
) {
  obj.userData = {
    ...(obj.userData || {}),
    pickId,
    tooltipTitle,
    tooltipSub,
    focusTarget: focusTarget.clone(),
    focusOffset: (focusOffset || new THREE.Vector3(0, 1.4, 4.6)).clone(),
  };
}

/* =========================================================================
 * 1. CENTRAL COMMAND CENTRE (/dashboard)
 * ========================================================================= */
function buildCommandRoom(mats: FacilityMaterialSet, data: FacilityRoomData): BuiltRoom {
  const meta = FACILITY_ROOMS.command;
  const group = new THREE.Group();
  group.add(createFacilityRotunda(17.0, mats, meta.accentNum));
  group.add(createCircularDais(3.2, mats, meta.accentNum));

  // Monumental multi-ring holographic security core
  const coreGroup = new THREE.Group();
  coreGroup.position.set(0, 2.75, 0);
  group.add(coreGroup);

  const innerCrystal = new THREE.Mesh(
    new THREE.OctahedronGeometry(1.12, 0),
    new THREE.MeshPhysicalMaterial({
      color: 0x22d3ee,
      emissive: 0x06b6d4,
      emissiveIntensity: 0.52,
      metalness: 0.35,
      roughness: 0.12,
      transparent: true,
      opacity: 0.9,
      clearcoat: 1.0,
    })
  );
  coreGroup.add(innerCrystal);

  const cageGeo = new THREE.IcosahedronGeometry(1.55, 1);
  const cageEdges = new THREE.EdgesGeometry(cageGeo);
  cageGeo.dispose();
  const coreCage = new THREE.LineSegments(
    cageEdges,
    new THREE.LineBasicMaterial({ color: 0xf0d9a3, transparent: true, opacity: 0.52 })
  );
  coreGroup.add(coreCage);

  const ringA = new THREE.Mesh(new THREE.TorusGeometry(2.15, 0.055, 14, 96), mats.brassMat);
  ringA.rotation.x = Math.PI * 0.36;
  coreGroup.add(ringA);

  const ringB = new THREE.Mesh(new THREE.TorusGeometry(2.65, 0.042, 12, 96), mats.titaniumMat);
  ringB.rotation.set(Math.PI * 0.52, 0.4, 0.25);
  coreGroup.add(ringB);

  const ringC = new THREE.Mesh(
    new THREE.TorusGeometry(2.95, 0.024, 10, 96),
    new THREE.MeshBasicMaterial({ color: 0x22d3ee, transparent: true, opacity: 0.7 })
  );
  ringC.rotation.set(Math.PI / 2, 0, 0);
  coreGroup.add(ringC);

  // Subtle vertical light projection column
  const beam = new THREE.Mesh(
    new THREE.CylinderGeometry(1.45, 2.55, 7.2, 32, 1, true),
    new THREE.MeshBasicMaterial({
      color: 0x06b6d4,
      transparent: true,
      opacity: 0.05,
      side: THREE.DoubleSide,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
    })
  );
  beam.position.y = 3.8;
  group.add(beam);

  const stations =
    data.command?.stations && data.command.stations.length > 0
      ? data.command.stations
      : [
          { id: "screening", label: "Identity Screening", shortLabel: "SCREENING", href: "/screening/new", metric: "INTAKE BAY", sub: "Upload Lab", colorHex: "#D6B36A", colorNum: 0xd6b36a },
          { id: "forensics", label: "Document Forensics", shortLabel: "FORENSICS", href: "/forensics", metric: "OPTICS LAB", sub: "Layer Stack", colorHex: "#60A5FA", colorNum: 0x60a5fa },
          { id: "verify", label: "Integrity Check", shortLabel: "VERIFY", href: "/verify", metric: "SHA-256", sub: "Cipher Vault", colorHex: "#55D6C2", colorNum: 0x55d6c2 },
          { id: "ledger", label: "Security Ledger", shortLabel: "LEDGER", href: "/ledger", metric: "HMAC CHAIN", sub: "Internal Rail", colorHex: "#22C55E", colorNum: 0x22c55e },
          { id: "analytics", label: "Analytics Centre", shortLabel: "ANALYTICS", href: "/analytics", metric: "OBSERVATORY", sub: "Live Data", colorHex: "#FBBF24", colorNum: 0xfbbf24 },
          { id: "history", label: "Case History", shortLabel: "HISTORY", href: "/history", metric: "ARCHIVE HALL", sub: "Dossiers", colorHex: "#94A3B8", colorNum: 0x94a3b8 },
          { id: "audit", label: "Audit Logs", shortLabel: "AUDIT", href: "/audit", metric: "ADMIN ONLY", sub: "HMAC Stream", colorHex: "#F87171", colorNum: 0xf87171 },
          { id: "settings", label: "System Settings", shortLabel: "SETTINGS", href: "/settings", metric: "OPS CORE", sub: "Security", colorHex: "#F0D9A3", colorNum: 0xf0d9a3 },
        ];

  const pickables: THREE.Object3D[] = [];
  const stationRefs: Array<{ id: string; beaconRing: THREE.Mesh; screenMesh: THREE.Mesh }> = [];
  const stationRadius = 7.4;

  stations.forEach((st, idx) => {
    const ang = (idx / stations.length) * Math.PI * 2 - Math.PI / 2 + 0.25;
    const sx = Math.cos(ang) * stationRadius;
    const sz = Math.sin(ang) * stationRadius;
    const built = createConsoleStation({
      id: st.id,
      kicker: st.sub || st.shortLabel,
      title: st.shortLabel,
      metric: st.metric,
      accentHex: st.colorHex,
      accentNum: st.colorNum,
      mats,
    });
    built.group.position.set(sx, 0, sz);
    built.group.lookAt(0, 0, 0);
    group.add(built.group);

    const focus = new THREE.Vector3(sx, 1.8, sz);
    const outDir = new THREE.Vector3(sx, 0, sz).normalize().multiplyScalar(-4.2);
    outDir.y = 1.1;
    stampMeta(built.hitTarget, st.id, st.label, `${st.metric} • Click to focus`, focus, outDir);
    stampMeta(built.screenMesh, st.id, st.label, `${st.metric} • Click to focus`, focus, outDir);
    pickables.push(built.hitTarget, built.screenMesh);
    stationRefs.push({ id: st.id, beaconRing: built.beaconRing, screenMesh: built.screenMesh });
    addFloorConduit(group, new THREE.Vector3(0, 0, 0), new THREE.Vector3(sx, 0, sz), st.colorNum, 0.52);
  });

  const totalTxt = data.command ? `${data.command.totalCases} CASES` : "LIVE SYNC";
  const pendingTxt = data.command ? `${data.command.processedCases} DONE • ${data.command.pendingCases} QUEUE` : "AUTHENTICATED";
  const topTex = createHolographicScreenTexture("SENTINEL ATRIUM", "COMMAND CENTRE", `${totalTxt}  |  ${pendingTxt}`, "#22D3EE");
  const topDisplay = new THREE.Mesh(
    new THREE.PlaneGeometry(6.6, 1.72),
    new THREE.MeshBasicMaterial({ map: topTex, transparent: true, side: THREE.FrontSide })
  );
  topDisplay.position.set(0, 6.05, -6.8);
  group.add(topDisplay);

  const keyLight = new THREE.PointLight(0x22d3ee, 55, 28, 1.45);
  keyLight.position.set(0, 5.2, 2.5);
  group.add(keyLight);

  return {
    id: "command",
    group,
    pickables,
    cameraPos: new THREE.Vector3(0, 5.2, 13.2),
    cameraTarget: new THREE.Vector3(0, 2.0, -0.4),
    accentNum: meta.accentNum,
    update: (t, animate, selectedId, hoveredId) => {
      if (animate) {
        innerCrystal.rotation.y = t * 0.42;
        innerCrystal.rotation.x = Math.sin(t * 0.35) * 0.16;
        coreCage.rotation.y = -t * 0.2;
        ringA.rotation.z = t * 0.28;
        ringB.rotation.y = -t * 0.22;
        ringC.rotation.z = t * 0.15;
        coreGroup.position.y = 2.75 + Math.sin(t * 0.9) * 0.12;
      }
      stationRefs.forEach((s) => {
        const active = s.id === selectedId;
        const hov = s.id === hoveredId;
        (s.beaconRing.material as THREE.MeshBasicMaterial).opacity = active ? 0.98 : hov ? 0.8 : 0.38;
        s.beaconRing.scale.setScalar(active ? 1.2 : hov ? 1.1 : 1.0);
      });
    },
  };
}

/* =========================================================================
 * 2. IDENTITY VERIFICATION LABORATORY (/screening/new)
 * ========================================================================= */
function buildScreeningRoom(mats: FacilityMaterialSet, data: FacilityRoomData): BuiltRoom {
  const meta = FACILITY_ROOMS.screening;
  const sc = data.screening;
  const group = new THREE.Group();
  group.add(createFacilityRotunda(15.5, mats, meta.accentNum));
  group.add(createCircularDais(4.2, mats, meta.accentNum));

  const tableBase = new THREE.Mesh(new THREE.BoxGeometry(5.6, 0.95, 3.8), mats.obsidianMetalMat);
  tableBase.position.y = 0.82;
  group.add(tableBase);

  const tableTrim = new THREE.Mesh(new THREE.BoxGeometry(5.8, 0.12, 4.0), mats.brassMat);
  tableTrim.position.y = 1.32;
  group.add(tableTrim);

  const platen = new THREE.Mesh(
    new THREE.BoxGeometry(5.3, 0.08, 3.5),
    new THREE.MeshPhysicalMaterial({
      color: 0x0b1f36,
      emissive: 0x083344,
      emissiveIntensity: 0.35,
      metalness: 0.3,
      roughness: 0.1,
      transparent: true,
      opacity: 0.86,
      clearcoat: 1.0,
    })
  );
  platen.position.y = 1.42;
  group.add(platen);

  for (const [cx, cz] of [
    [-2.5, -1.6],
    [2.5, -1.6],
    [-2.5, 1.6],
    [2.5, 1.6],
  ]) {
    const post = new THREE.Mesh(new THREE.CylinderGeometry(0.06, 0.09, 1.9, 12), mats.titaniumMat);
    post.position.set(cx, 2.35, cz);
    group.add(post);
    const tip = new THREE.Mesh(
      new THREE.SphereGeometry(0.09, 12, 12),
      new THREE.MeshBasicMaterial({ color: 0xd6b36a })
    );
    tip.position.set(cx, 3.32, cz);
    group.add(tip);
  }

  const gantryArc = new THREE.Mesh(new THREE.TorusGeometry(3.5, 0.12, 12, 64, Math.PI), mats.titaniumMat);
  gantryArc.position.set(0, 1.45, -1.9);
  group.add(gantryArc);

  const scanHead = new THREE.Mesh(new THREE.CylinderGeometry(0.42, 0.58, 0.38, 16), mats.obsidianMetalMat);
  scanHead.position.set(0, 4.92, -0.4);
  group.add(scanHead);

  const scanLens = new THREE.Mesh(
    new THREE.RingGeometry(0.18, 0.34, 24),
    new THREE.MeshBasicMaterial({ color: 0x22d3ee, side: THREE.DoubleSide })
  );
  scanLens.rotation.x = Math.PI / 2;
  scanLens.position.set(0, 4.71, -0.4);
  group.add(scanLens);

  const docMat = new THREE.MeshStandardMaterial({
    color: 0xbac4d2,
    roughness: 0.94,
    metalness: 0.0,
    side: THREE.DoubleSide,
  });

  const fname = sc?.filename || "AWAITING DOCUMENT UPLOAD";
  const sub = sc?.filename ? `${sc.fileSizeKB ?? 0} KB • SHA-256 ${sc.sha256Short || "READY"}` : "JPG • PNG • WEBP • PDF (MAX 15 MB)";
  let docTex: THREE.Texture = createHolographicScreenTexture("INSPECTION SURFACE", fname, sub, sc?.filename ? "#22D3EE" : "#D6B36A");
  docMat.map = docTex;
  const docMesh = new THREE.Mesh(new THREE.PlaneGeometry(4.1, 2.7), docMat);
  docMesh.rotation.x = -Math.PI / 2.28;
  docMesh.position.set(0, 2.25, 0.15);
  stampMeta(docMesh, "doc-platen", fname, "Uploaded evidence on 3D platen", new THREE.Vector3(0, 2.2, 0.15), new THREE.Vector3(0, 2.3, 4.2));
  group.add(docMesh);

  let disposed = false;
  if (sc?.previewUrl) {
    const img = new Image();
    img.onload = () => {
      if (disposed) return;
      const aspect = img.naturalWidth / Math.max(img.naturalHeight, 1);
      const dw = aspect >= 1.35 ? 4.15 : Math.max(2.0, 2.75 * aspect);
      const dh = dw / Math.max(aspect, 0.4);
      docMesh.scale.set(dw / 4.1, dh / 2.7, 1);
      const t = new THREE.Texture(img);
      t.colorSpace = THREE.SRGBColorSpace;
      t.needsUpdate = true;
      docTex.dispose();
      docTex = t;
      docMat.map = t;
      docMat.needsUpdate = true;
    };
    img.src = sc.previewUrl;
  }

  const bTmp = new THREE.PlaneGeometry(4.3, 2.9);
  const bEdges = new THREE.EdgesGeometry(bTmp);
  bTmp.dispose();
  const boundaryFrame = new THREE.LineSegments(
    bEdges,
    new THREE.LineBasicMaterial({ color: 0xd6b36a, transparent: true, opacity: 0.85 })
  );
  boundaryFrame.rotation.copy(docMesh.rotation);
  boundaryFrame.position.set(0, 2.32, 0.18);
  group.add(boundaryFrame);

  const scanBar = new THREE.Mesh(
    new THREE.BoxGeometry(4.45, 0.04, 0.12),
    new THREE.MeshBasicMaterial({ color: 0x22d3ee, transparent: true, opacity: 0.9 })
  );
  scanBar.position.set(0, 2.45, 0.15);
  group.add(scanBar);

  const stages = [
    { code: "UPLOAD", label: "01 UPLOAD" },
    { code: "PREPROCESS", label: "02 ALIGN" },
    { code: "OCR", label: "03 OCR" },
    { code: "FORENSICS", label: "04 FORENSICS" },
    { code: "SCORING", label: "05 TRUST" },
    { code: "COMPLETED", label: "06 LEDGER" },
  ];
  const stageBeacons: Array<{ code: string; mat: THREE.MeshBasicMaterial }> = [];
  stages.forEach((st, idx) => {
    const ang = -Math.PI * 0.82 + (idx / (stages.length - 1)) * Math.PI * 0.64;
    const x = Math.cos(ang) * 7.2;
    const z = Math.sin(ang) * 7.2;
    const col = new THREE.Mesh(new THREE.BoxGeometry(0.68, 2.5, 0.34), mats.titaniumMat);
    col.position.set(x, 1.25, z);
    col.lookAt(0, 1.25, 0);
    group.add(col);
    const lightMat = new THREE.MeshBasicMaterial({ color: 0x334155, transparent: true, opacity: 0.82 });
    const strip = new THREE.Mesh(new THREE.BoxGeometry(0.46, 0.16, 0.38), lightMat);
    strip.position.set(x, 2.25, z);
    strip.lookAt(0, 2.25, 0);
    group.add(strip);
    stageBeacons.push({ code: st.code, mat: lightMat });
    const spTex = createPlateLabelTexture(st.label, "", "#D6B36A");
    const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: spTex, transparent: true, depthWrite: false }));
    sp.position.set(x, 3.05, z);
    sp.scale.set(1.75, 0.4, 1);
    group.add(sp);
  });

  const labSpot = new THREE.PointLight(0xf0d9a3, 26, 22, 1.4);
  labSpot.position.set(0, 5.2, 2.5);
  group.add(labSpot);

  return {
    id: "screening",
    group,
    pickables: [docMesh],
    cameraPos: new THREE.Vector3(0, 5.0, 9.6),
    cameraTarget: new THREE.Vector3(0, 2.0, -0.3),
    accentNum: meta.accentNum,
    update: (t, animate, _s, _h, latestData) => {
      const live = latestData.screening;
      const active = Boolean(live?.isProcessing);
      const code = (live?.stageCode || "IDLE").toUpperCase();
      const done = code === "COMPLETED";
      const fail = code === "FAILED";
      const sColor = fail ? 0xf87171 : done ? 0x22c55e : active ? 0x22d3ee : 0xd6b36a;
      (boundaryFrame.material as THREE.LineBasicMaterial).color.setHex(sColor);
      (scanBar.material as THREE.MeshBasicMaterial).color.setHex(active ? 0x22d3ee : sColor);

      if (animate) {
        docMesh.position.y = 2.25 + Math.sin(t * 1.1) * 0.08;
        boundaryFrame.position.y = docMesh.position.y + 0.06;
        scanBar.visible = true;
        const sweep = Math.sin(t * (active ? 2.8 : 0.75)) * 1.05;
        scanBar.position.set(0, docMesh.position.y + 0.14 + sweep * 0.16, 0.15 + sweep);
      } else {
        scanBar.visible = false;
      }

      const stageRank =
        code === "COMPLETED" ? 6 : code === "SCORING" ? 5 : code === "FORENSICS" ? 4 : code === "OCR" ? 3 : code === "PREPROCESS" ? 2 : code === "UPLOAD" || active ? 1 : 0;
      stageBeacons.forEach((sb, i) => {
        if (fail) sb.mat.color.setHex(0xf87171);
        else if (i < stageRank) sb.mat.color.setHex(done ? 0x22c55e : 0x22d3ee);
        else if (i === stageRank && active) sb.mat.color.setHex(0xd6b36a);
        else sb.mat.color.setHex(0x334155);
      });
    },
    dispose: () => {
      disposed = true;
      docTex.dispose();
    },
  };
}

/* =========================================================================
 * 3. DOCUMENT FORENSICS LAB & EVIDENCE CHAMBER (/forensics & /screening/[caseId])
 * Maps REAL authenticated document, preprocessed & ELA heatmap blob textures
 * directly onto suspended 3D glass plates + real suspicious_regions boxes!
 * ========================================================================= */
function buildForensicsRoom(mats: FacilityMaterialSet, data: FacilityRoomData): BuiltRoom {
  const meta = FACILITY_ROOMS.forensics;
  const fd = data.forensics;
  const group = new THREE.Group();
  group.add(createFacilityRotunda(16.0, mats, meta.accentNum));
  group.add(createCircularDais(3.6, mats, meta.accentNum));

  const pickables: THREE.Object3D[] = [];
  const layerMeshes: Array<{ id: string; group: THREE.Group; baseY: number; frame: THREE.LineSegments }> = [];
  const nodeRefs: Array<{ key: string; mesh: THREE.Mesh; ring: THREE.Mesh }> = [];
  const extraTextures: THREE.Texture[] = [];
  const trustGroup = new THREE.Group();
  const stackGroup = new THREE.Group();
  group.add(stackGroup);
  group.add(trustGroup);

  let disposed = false;

  if (fd?.mode === "case") {
    const layers =
      fd.layers && fd.layers.length > 0
        ? fd.layers
        : [
            { id: "layer-original", label: "01 ORIGINAL EVIDENCE", sub: "SHA-256 Preserved Source", status: "READY", colorHex: "#D6B36A", colorNum: 0xd6b36a },
            { id: "layer-preprocess", label: "02 ALIGNED / PREPROCESSED", sub: "Boundary & Deskew Surface", status: "CHECKED", colorHex: "#22D3EE", colorNum: 0x22d3ee },
            { id: "layer-ela", label: "03 ELA HEATMAP", sub: "Uncalibrated Heuristic Layer", status: "DIAGNOSTIC", colorHex: "#60A5FA", colorNum: 0x60a5fa },
            { id: "layer-roi", label: "04 DIAGNOSTIC SIGNALS", sub: "ORB / Noise Diagnostic Only", status: "DIAGNOSTIC", colorHex: "#FBBF24", colorNum: 0xfbbf24 },
          ];

    layers.forEach((ly, idx) => {
      const lg = new THREE.Group();
      const baseY = 1.2 + idx * 0.92;
      lg.position.set(0, baseY, 0);

      const plateW = 4.6;
      const plateH = 2.65;

      // Default honest diagnostic readout texture (upgraded immediately if authenticated imageUrl exists!)
      const fallbackTex = createHolographicScreenTexture(
        ly.status,
        ly.label,
        ly.imageUrl ? "LOADING AUTHENTICATED ARTIFACT…" : ly.sub,
        ly.colorHex
      );
      extraTextures.push(fallbackTex);

      const plateMat = new THREE.MeshPhysicalMaterial({
        map: fallbackTex,
        color: 0xd0d8e4,
        transparent: true,
        opacity: 0.94,
        roughness: 0.55,
        metalness: 0.04,
        side: THREE.DoubleSide,
      });

      const plate = new THREE.Mesh(new THREE.PlaneGeometry(plateW, plateH), plateMat);
      plate.rotation.x = -Math.PI * 0.26;
      stampMeta(plate, ly.id, ly.label, `${ly.status} • ${ly.sub}`, new THREE.Vector3(0, baseY, 0), new THREE.Vector3(0, 2.0, 5.2));
      lg.add(plate);
      pickables.push(plate);

      // Subtle translucent glass rim bezel around plate
      const tmpG = new THREE.PlaneGeometry(plateW + 0.12, plateH + 0.12);
      const eG = new THREE.EdgesGeometry(tmpG);
      tmpG.dispose();
      const frame = new THREE.LineSegments(
        eG,
        new THREE.LineBasicMaterial({ color: ly.colorNum, transparent: true, opacity: 0.85 })
      );
      frame.rotation.copy(plate.rotation);
      lg.add(frame);

      // Floating compact header tag left of the plate so real document pixels remain 100% unobstructed
      const tagTex = createPlateLabelTexture(ly.label, `${ly.status} • ${ly.imageUrl ? "REAL ARTIFACT" : "DIAGNOSTIC"}`, ly.colorHex);
      extraTextures.push(tagTex);
      const tag = new THREE.Sprite(new THREE.SpriteMaterial({ map: tagTex, transparent: true, depthWrite: false }));
      tag.position.set(-plateW * 0.78, 0.12, 0.2);
      tag.scale.set(2.1, 0.46, 1);
      lg.add(tag);

      // Map REAL authenticated blob image onto the 3D glass plate while preserving aspect ratio!
      if (ly.imageUrl) {
        const img = new Image();
        const applyLoadedImage = () => {
          if (disposed || img.naturalWidth <= 0) return;
          const natW = img.naturalWidth || 1;
          const natH = img.naturalHeight || 1;
          const aspect = natW / natH;
          const drawW = aspect >= plateW / plateH ? plateW : plateH * aspect;
          const drawH = drawW / aspect;
          plate.scale.set(drawW / plateW, drawH / plateH, 1);
          frame.scale.set(drawW / plateW, drawH / plateH, 1);

          const realTex = new THREE.Texture(img);
          realTex.colorSpace = THREE.SRGBColorSpace;
          realTex.anisotropy = 4;
          realTex.needsUpdate = true;
          extraTextures.push(realTex);
          plateMat.map = realTex;
          plateMat.color.setHex(0xc2ccd8);
          plateMat.roughness = 0.84;
          plateMat.metalness = 0.02;
          plateMat.opacity = ly.id === "layer-ela" ? 0.94 : 0.99;
          plateMat.needsUpdate = true;

          // Overlay real suspicious_regions bounding boxes & interactive pins when present
          if (Array.isArray(ly.regions) && ly.regions.length > 0) {
            const boxGroup = new THREE.Group();
            boxGroup.rotation.copy(plate.rotation);
            boxGroup.position.set(0, 0, 0.04);
            ly.regions.slice(0, 12).forEach((rg, rIdx) => {
              const isNorm = rg.x <= 1.0 && rg.y <= 1.0 && rg.w <= 1.0 && rg.h <= 1.0;
              const rx = isNorm ? rg.x : rg.x / (ly.naturalWidth || natW);
              const ry = isNorm ? rg.y : rg.y / (ly.naturalHeight || natH);
              const rw = isNorm ? rg.w : rg.w / (ly.naturalWidth || natW);
              const rh = isNorm ? rg.h : rg.h / (ly.naturalHeight || natH);

              const cw = Math.max(0.06, Math.min(drawW, rw * drawW));
              const ch = Math.max(0.06, Math.min(drawH, rh * drawH));
              const cx = (rx + rw / 2 - 0.5) * drawW;
              const cy = (0.5 - (ry + rh / 2)) * drawH;

              const bTmp2 = new THREE.PlaneGeometry(cw, ch);
              const bEdge = new THREE.EdgesGeometry(bTmp2);
              bTmp2.dispose();
              const outline = new THREE.LineSegments(
                bEdge,
                new THREE.LineBasicMaterial({ color: 0xf87171, transparent: true, opacity: 0.92 })
              );
              outline.position.set(cx, cy, 0.02);
              boxGroup.add(outline);

              const pin = new THREE.Mesh(
                new THREE.SphereGeometry(0.075, 12, 12),
                new THREE.MeshBasicMaterial({ color: 0xf87171 })
              );
              pin.position.set(cx + cw / 2, cy + ch / 2, 0.08);
              stampMeta(
                pin,
                rg.id || `roi-${rIdx}`,
                `Anomaly Region #${rIdx + 1}`,
                rg.reason || "Diagnostic signal (weight 0.0)",
                new THREE.Vector3(0, baseY, 0),
                new THREE.Vector3(0, 1.8, 4.0)
              );
              boxGroup.add(pin);
              pickables.push(pin);
            });
            lg.add(boxGroup);
          }
        };
        img.onload = applyLoadedImage;
        img.onerror = () => {
          if (disposed) return;
          const errTex = createHolographicScreenTexture("DECODE ERROR", ly.label, "ARTIFACT UNAVAILABLE", "#F87171");
          extraTextures.push(errTex);
          plateMat.map = errTex;
          plateMat.needsUpdate = true;
        };
        img.src = ly.imageUrl;
        if (img.complete && img.naturalWidth > 0) applyLoadedImage();
      }

      stackGroup.add(lg);
      layerMeshes.push({ id: ly.id, group: lg, baseY: idx, frame });
    });

    // Evidence Intelligence Chamber (Trust Assessment spatial graph)
    const tNodes = fd.trustNodes || [];
    const hubCore = new THREE.Mesh(
      new THREE.IcosahedronGeometry(0.92, 1),
      new THREE.MeshPhysicalMaterial({
        color: 0xd6b36a,
        emissive: 0x06b6d4,
        emissiveIntensity: 0.42,
        metalness: 0.62,
        roughness: 0.16,
        clearcoat: 1.0,
      })
    );
    hubCore.position.y = 2.6;
    trustGroup.add(hubCore);

    const hubRing = new THREE.Mesh(new THREE.TorusGeometry(1.38, 0.04, 12, 64), mats.brassMat);
    hubRing.position.y = 2.6;
    hubRing.rotation.x = Math.PI * 0.42;
    trustGroup.add(hubRing);

    const scoreSp = new THREE.Sprite(
      new THREE.SpriteMaterial({
        map: createPlateLabelTexture(fd.trustScoreLabel || "TRUST CHAMBER", "NON-PROBABILISTIC INDEX", "#D6B36A"),
        transparent: true,
        depthWrite: false,
      })
    );
    scoreSp.position.set(0, 4.2, 0);
    scoreSp.scale.set(2.8, 0.62, 1);
    trustGroup.add(scoreSp);

    tNodes.forEach((n, idx) => {
      const ang = (idx / Math.max(tNodes.length, 1)) * Math.PI * 2;
      const rad = 5.1;
      const st = (n.status || "").toUpperCase();
      const col =
        st === "VERIFIED" || st === "PASS" ? { hex: "#22C55E", num: 0x22c55e }
        : st === "FAILED" || st === "FAIL" ? { hex: "#F87171", num: 0xf87171 }
        : st === "INCONCLUSIVE" || st === "REVIEW" ? { hex: "#FBBF24", num: 0xfbbf24 }
        : st === "NOT_AVAILABLE" ? { hex: "#60A5FA", num: 0x60a5fa }
        : { hex: "#64748B", num: 0x64748b };

      const pos = new THREE.Vector3(Math.cos(ang) * rad, 2.1 + Math.sin(idx * 1.7) * 0.7, Math.sin(ang) * rad);
      const pillar = new THREE.Mesh(new THREE.CylinderGeometry(0.11, 0.19, pos.y, 12), mats.titaniumMat);
      pillar.position.set(pos.x, pos.y / 2, pos.z);
      trustGroup.add(pillar);

      const orb = new THREE.Mesh(
        new THREE.OctahedronGeometry(0.46, 0),
        new THREE.MeshPhysicalMaterial({ color: col.num, emissive: col.num, emissiveIntensity: 0.45, metalness: 0.48, roughness: 0.18 })
      );
      orb.position.copy(pos);
      stampMeta(orb, n.key, n.label, `${n.status} • ${n.scoreText}`, pos, new THREE.Vector3(0, 1.4, 4.4));
      trustGroup.add(orb);
      pickables.push(orb);

      const ring = new THREE.Mesh(
        new THREE.TorusGeometry(0.72, 0.028, 8, 40),
        new THREE.MeshBasicMaterial({ color: col.num, transparent: true, opacity: 0.5 })
      );
      ring.rotation.x = Math.PI / 2;
      ring.position.set(pos.x, 0.15, pos.z);
      trustGroup.add(ring);

      const lineGeo = new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(0, 2.6, 0), pos]);
      trustGroup.add(new THREE.Line(lineGeo, new THREE.LineBasicMaterial({ color: col.num, transparent: true, opacity: 0.45 })));

      const sp = new THREE.Sprite(
        new THREE.SpriteMaterial({ map: createPlateLabelTexture(n.label, `${n.status} • ${n.scoreText}`, col.hex), transparent: true, depthWrite: false })
      );
      sp.position.set(pos.x, pos.y + 0.98, pos.z);
      sp.scale.set(2.55, 0.56, 1);
      stampMeta(sp, n.key, n.label, `${n.status} • ${n.scoreText}`, pos, new THREE.Vector3(0, 1.4, 4.4));
      trustGroup.add(sp);
      pickables.push(sp);

      nodeRefs.push({ key: n.key, mesh: orb, ring });
    });
  } else {
    const methLayers = [
      { id: "0", title: "ELA RECOMPRESSION", sub: "Uncalibrated Heuristic", hex: "#FBBF24", num: 0xfbbf24 },
      { id: "1", title: "NOISE RESIDUAL", sub: "Diagnostic (Wt 0.0)", hex: "#94A3B8", num: 0x94a3b8 },
      { id: "2", title: "ORB COPY-MOVE", sub: "Diagnostic (Wt 0.0)", hex: "#94A3B8", num: 0x94a3b8 },
      { id: "3", title: "2D FFT SPECTRUM", sub: "Uncalibrated Heuristic", hex: "#FBBF24", num: 0xfbbf24 },
      { id: "4", title: "ICAO MRZ CHECKSUM", sub: "Non-Crypto Syntax", hex: "#60A5FA", num: 0x60a5fa },
      { id: "5", title: "CROSS-DOC MATCH", sub: "Local OCR Consistency", hex: "#22C55E", num: 0x22c55e },
    ];
    methLayers.forEach((ml, idx) => {
      const ang = -Math.PI * 0.78 + (idx / 5) * Math.PI * 0.56;
      const r = 6.2;
      const x = Math.cos(ang) * r;
      const z = Math.sin(ang) * r;
      const built = createConsoleStation({
        id: ml.id,
        kicker: `LAYER ${idx + 1}`,
        title: ml.title,
        metric: ml.sub,
        accentHex: ml.hex,
        accentNum: ml.num,
        mats,
      });
      built.group.position.set(x, 0, z);
      built.group.lookAt(0, 0, 0);
      stackGroup.add(built.group);
      const focus = new THREE.Vector3(x, 1.8, z);
      const outDir = new THREE.Vector3(x, 0, z).normalize().multiplyScalar(-4.2);
      outDir.y = 1.0;
      stampMeta(built.hitTarget, ml.id, ml.title, ml.sub, focus, outDir);
      stampMeta(built.screenMesh, ml.id, ml.title, ml.sub, focus, outDir);
      pickables.push(built.hitTarget, built.screenMesh);
      addFloorConduit(stackGroup, new THREE.Vector3(0, 0, 0), new THREE.Vector3(x, 0, z), ml.num, 0.48);
    });

    const prism = new THREE.Mesh(
      new THREE.CylinderGeometry(1.1, 1.1, 3.2, 6),
      new THREE.MeshPhysicalMaterial({ color: 0x1d4ed8, emissive: 0x06b6d4, emissiveIntensity: 0.42, metalness: 0.35, roughness: 0.12, transparent: true, opacity: 0.76 })
    );
    prism.position.y = 2.4;
    stackGroup.add(prism);
  }

  const keyL = new THREE.PointLight(0x60a5fa, 50, 26, 1.45);
  keyL.position.set(0, 5.8, 3.0);
  group.add(keyL);

  return {
    id: "forensics",
    group,
    pickables,
    cameraPos: new THREE.Vector3(0, 4.6, 12.2),
    cameraTarget: new THREE.Vector3(0, 2.55, -0.2),
    accentNum: meta.accentNum,
    update: (t, animate, selectedId, _hov, latestData) => {
      const fLive = latestData.forensics;
      const showTrust = fLive?.mode === "case" && fLive.viewTab === "trust" && trustGroup.children.length > 0;
      stackGroup.visible = !showTrust;
      trustGroup.visible = showTrust;

      const spread = fLive?.explodeFactor ?? 1.0;
      layerMeshes.forEach((lm) => {
        lm.group.position.y = 1.0 + lm.baseY * (0.48 + spread * 0.72) + (animate ? Math.sin(t * 0.9 + lm.baseY) * 0.03 : 0);
        if (animate) lm.group.rotation.y = Math.sin(t * 0.22) * 0.04;
        (lm.frame.material as THREE.LineBasicMaterial).opacity = selectedId === lm.id ? 1.0 : 0.7;
      });

      nodeRefs.forEach((nr, i) => {
        const active = selectedId === nr.key;
        nr.mesh.scale.setScalar(active ? 1.32 : 1.0);
        if (animate) nr.mesh.rotation.y = t * (active ? 0.9 : 0.35) + i;
        (nr.ring.material as THREE.MeshBasicMaterial).opacity = active ? 0.95 : 0.44;
      });
    },
    dispose: () => {
      disposed = true;
      for (const tex of extraTextures) tex.dispose();
    },
  };
}

/* =========================================================================
 * 4. CRYPTOGRAPHIC SECURITY CHAMBER (/verify)
 * Articulated multi-ring cipher vault assembly with glass outer shell,
 * rotating inner etched cage, magnetic containment caps, and beveled columns.
 * ========================================================================= */
function buildVerifyRoom(mats: FacilityMaterialSet, data: FacilityRoomData): BuiltRoom {
  const meta = FACILITY_ROOMS.verify;
  const group = new THREE.Group();
  group.add(createFacilityRotunda(15.0, mats, meta.accentNum));
  group.add(createCircularDais(4.5, mats, meta.accentNum));

  // Reinforced octagonal vault frame
  const vaultRing = new THREE.Mesh(new THREE.TorusGeometry(4.65, 0.28, 10, 8), mats.titaniumMat);
  vaultRing.position.set(0, 3.25, -1.6);
  group.add(vaultRing);

  const vaultBrass = new THREE.Mesh(new THREE.TorusGeometry(4.32, 0.06, 10, 8), mats.brassMat);
  vaultBrass.position.set(0, 3.25, -1.6);
  group.add(vaultBrass);

  // Articulated Cryptographic Vault Assembly
  const vaultGroup = new THREE.Group();
  vaultGroup.position.y = 2.68;
  group.add(vaultGroup);

  const coreMat = new THREE.MeshPhysicalMaterial({
    color: 0x0b2e4d,
    emissive: 0x22d3ee,
    emissiveIntensity: 0.6,
    metalness: 0.45,
    roughness: 0.14,
    clearcoat: 1.0,
  });
  const innerCore = new THREE.Mesh(new THREE.IcosahedronGeometry(0.86, 1), coreMat);
  vaultGroup.add(innerCore);

  const glassShell = new THREE.Mesh(
    new THREE.SphereGeometry(1.32, 24, 24),
    new THREE.MeshPhysicalMaterial({
      color: 0x1e3a5f,
      metalness: 0.1,
      roughness: 0.08,
      transparent: true,
      opacity: 0.28,
      clearcoat: 1.0,
      depthWrite: false,
    })
  );
  vaultGroup.add(glassShell);

  const cageTmp = new THREE.DodecahedronGeometry(1.48, 0);
  const cageLines = new THREE.LineSegments(
    new THREE.EdgesGeometry(cageTmp),
    new THREE.LineBasicMaterial({ color: 0x55d6c2, transparent: true, opacity: 0.58 })
  );
  cageTmp.dispose();
  vaultGroup.add(cageLines);

  // Top & bottom magnetic containment caps
  for (const sy of [-1.62, 1.62]) {
    const cap = new THREE.Mesh(new THREE.CylinderGeometry(0.68, 0.88, 0.22, 8), mats.titaniumMat);
    cap.position.y = sy;
    vaultGroup.add(cap);
    const collar = new THREE.Mesh(new THREE.TorusGeometry(0.76, 0.035, 8, 24), mats.brassMat);
    collar.rotation.x = Math.PI / 2;
    collar.position.y = sy + (sy > 0 ? -0.1 : 0.1);
    vaultGroup.add(collar);
  }

  const cipherRing1 = new THREE.Mesh(new THREE.TorusGeometry(2.25, 0.075, 14, 72), mats.brassMat);
  vaultGroup.add(cipherRing1);
  const cipherRing2 = new THREE.Mesh(new THREE.TorusGeometry(2.75, 0.055, 12, 72), mats.titaniumMat);
  vaultGroup.add(cipherRing2);
  const cipherRing3 = new THREE.Mesh(
    new THREE.TorusGeometry(3.1, 0.028, 10, 72),
    new THREE.MeshBasicMaterial({ color: 0x55d6c2, transparent: true, opacity: 0.65 })
  );
  vaultGroup.add(cipherRing3);

  stampMeta(innerCore, "vault-core", "Cryptographic Vault Core", "SHA-256 internal ledger chamber", new THREE.Vector3(0, 2.68, 0), new THREE.Vector3(0, 1.2, 5.8));

  const hex = (data.verify?.sha256 || "").replace(/[^0-9a-fA-F]/g, "").slice(0, 16);
  const pickables: THREE.Object3D[] = [innerCore];
  const nibbleCols: Array<{ mesh: THREE.Mesh; capMat: THREE.MeshBasicMaterial }> = [];

  for (let i = 0; i < 16; i++) {
    const a = (i / 16) * Math.PI * 2;
    const val = hex[i] ? parseInt(hex[i], 16) / 15 : 0.35;
    const h = 0.62 + val * 1.95;
    const px = Math.cos(a) * 3.62;
    const pz = Math.sin(a) * 3.62;

    const plinth = new THREE.Mesh(new THREE.BoxGeometry(0.44, 0.14, 0.44), mats.titaniumMat);
    plinth.position.set(px, 0.4, pz);
    plinth.lookAt(0, 0.4, 0);
    group.add(plinth);

    const col = new THREE.Mesh(
      new THREE.CylinderGeometry(0.14, 0.18, h, 8),
      new THREE.MeshPhysicalMaterial({
        color: i % 2 === 0 ? 0x1e40af : 0x856835,
        emissive: i % 2 === 0 ? 0x06b6d4 : 0xd6b36a,
        emissiveIntensity: 0.32,
        metalness: 0.68,
        roughness: 0.2,
      })
    );
    col.position.set(px, h / 2 + 0.46, pz);
    stampMeta(col, `nibble-${i}`, `Digest Nibble #${i + 1}`, `Hex: ${hex[i] || "idle"}`, new THREE.Vector3(px, h / 2 + 0.46, pz), new THREE.Vector3(0, 1.4, 4.2));
    group.add(col);
    pickables.push(col);

    const capMat = new THREE.MeshBasicMaterial({ color: i % 2 === 0 ? 0x22d3ee : 0xf0d9a3 });
    const led = new THREE.Mesh(new THREE.CylinderGeometry(0.13, 0.13, 0.08, 8), capMat);
    led.position.set(px, h + 0.5, pz);
    group.add(led);
    nibbleCols.push({ mesh: col, capMat });
  }

  const chamberLight = new THREE.PointLight(0x55d6c2, 55, 24, 1.4);
  chamberLight.position.set(0, 4.8, 2.5);
  group.add(chamberLight);

  return {
    id: "verify",
    group,
    pickables,
    cameraPos: new THREE.Vector3(0, 4.4, 10.6),
    cameraTarget: new THREE.Vector3(0, 2.2, -0.4),
    accentNum: meta.accentNum,
    update: (t, animate, _s, _h, latestData) => {
      const st = latestData.verify?.status || "IDLE";
      const col =
        st === "EXACT_MATCH" ? 0x22c55e
        : st === "NO_MATCH" ? 0xfbbf24
        : st === "ERROR" ? 0xf87171
        : 0x22d3ee;

      coreMat.emissive.setHex(col);
      coreMat.emissiveIntensity = st === "CHECKING" ? 1.15 : 0.55;
      (cageLines.material as THREE.LineBasicMaterial).color.setHex(col);
      (cipherRing3.material as THREE.MeshBasicMaterial).color.setHex(col);
      chamberLight.color.setHex(col);

      const speed = st === "CHECKING" ? 2.4 : 0.42;
      if (animate) {
        innerCore.rotation.y = t * speed;
        cageLines.rotation.y = -t * speed * 0.45;
        cipherRing1.rotation.set(t * speed * 0.5, t * speed * 0.3, 0);
        cipherRing2.rotation.set(-t * speed * 0.35, t * speed * 0.4, 0.35);
        cipherRing3.rotation.set(0.5, -t * speed * 0.25, t * speed * 0.3);
        nibbleCols.forEach((nc, i) => {
          nc.mesh.scale.y = 1 + Math.sin(t * (st === "CHECKING" ? 4.2 : 1.3) + i * 0.4) * 0.06;
        });
      }
    },
  };
}

/* =========================================================================
 * 5. CRYPTOGRAPHIC LEDGER VAULT (/ledger)
 * ========================================================================= */
function buildLedgerRoom(mats: FacilityMaterialSet, data: FacilityRoomData): BuiltRoom {
  const meta = FACILITY_ROOMS.ledger;
  const group = new THREE.Group();

  const floor = new THREE.Mesh(new THREE.PlaneGeometry(40, 96), mats.floorMat);
  floor.rotation.x = -Math.PI / 2;
  floor.position.set(16, 0, 0);
  group.add(floor);

  const blocks =
    data.ledger?.blocks && data.ledger.blocks.length > 0
      ? data.ledger.blocks.slice(0, 20)
      : [{ id: "empty", seq: 0, caseId: "INTERNAL CHAIN", hashShort: "NO ENTRIES", status: "UNKNOWN" as const }];

  const spacing = 3.2;
  for (let i = 0; i < Math.max(8, blocks.length); i += 2) {
    const px = i * spacing;
    for (const side of [-1, 1]) {
      const pyl = createStructuralPylon(7.5, mats, meta.accentNum);
      pyl.position.set(px, 0, side * 11.2);
      group.add(pyl);
    }
    const arch = new THREE.Mesh(new THREE.BoxGeometry(0.42, 0.38, 22.8), mats.titaniumMat);
    arch.position.set(px, 7.6, 0);
    group.add(arch);
  }

  const spineLen = Math.max(blocks.length, 4) * spacing + 4;
  const spine = new THREE.Mesh(new THREE.BoxGeometry(spineLen, 0.36, 1.85), mats.obsidianMetalMat);
  spine.position.set(spineLen / 2 - 2, 0.18, 0);
  group.add(spine);

  const pickables: THREE.Object3D[] = [];
  const blockRefs: Array<{ idx: number; mesh: THREE.Mesh; ring: THREE.Mesh }> = [];

  blocks.forEach((b, idx) => {
    const x = idx * spacing;
    const colHex =
      b.status === "VALID" ? "#22C55E" : b.status === "LEGACY" ? "#FBBF24" : b.status === "INVALID" ? "#F87171" : "#60A5FA";
    const colNum =
      b.status === "VALID" ? 0x22c55e : b.status === "LEGACY" ? 0xfbbf24 : b.status === "INVALID" ? 0xf87171 : 0x60a5fa;

    const plinth = new THREE.Mesh(new THREE.BoxGeometry(1.9, 0.45, 1.5), mats.titaniumMat);
    plinth.position.set(x, 0.56, 0);
    group.add(plinth);

    const mono = new THREE.Mesh(
      new THREE.BoxGeometry(1.65, 2.0, 1.25),
      new THREE.MeshPhysicalMaterial({ color: 0x0b1a2e, emissive: colNum, emissiveIntensity: 0.28, metalness: 0.72, roughness: 0.2, clearcoat: 0.9 })
    );
    mono.position.set(x, 1.85, 0);
    const focus = new THREE.Vector3(x, 1.85, 0);
    stampMeta(mono, String(idx), `Block #${b.seq} • ${b.caseId}`, `${b.status} • ${b.hashShort}`, focus, new THREE.Vector3(0.4, 1.6, 5.6));
    group.add(mono);
    pickables.push(mono);

    const cap = new THREE.Mesh(new THREE.BoxGeometry(1.75, 0.08, 1.35), mats.brassMat);
    cap.position.set(x, 2.89, 0);
    group.add(cap);

    const faceTex = createHolographicScreenTexture(`BLOCK #${b.seq}`, b.caseId, b.hashShort, colHex);
    const face = new THREE.Mesh(new THREE.PlaneGeometry(1.52, 0.88), new THREE.MeshBasicMaterial({ map: faceTex, transparent: true }));
    face.position.set(x, 1.9, 0.64);
    stampMeta(face, String(idx), `Block #${b.seq} • ${b.caseId}`, `${b.status} • ${b.hashShort}`, focus, new THREE.Vector3(0.4, 1.6, 5.6));
    group.add(face);
    pickables.push(face);

    const ring = new THREE.Mesh(
      new THREE.TorusGeometry(1.22, 0.035, 8, 40),
      new THREE.MeshBasicMaterial({ color: colNum, transparent: true, opacity: 0.35 })
    );
    ring.rotation.x = Math.PI / 2;
    ring.position.set(x, 0.38, 0);
    group.add(ring);

    if (idx < blocks.length - 1) {
      const link = new THREE.Mesh(
        new THREE.CylinderGeometry(0.06, 0.06, spacing - 1.55, 8),
        new THREE.MeshBasicMaterial({ color: colNum, transparent: true, opacity: 0.72 })
      );
      link.rotation.z = Math.PI / 2;
      link.position.set(x + spacing / 2, 1.85, 0);
      group.add(link);
    }
    blockRefs.push({ idx, mesh: mono, ring });
  });

  const vLight = new THREE.PointLight(0x22c55e, 55, 32, 1.35);
  vLight.position.set(4, 5.5, 4);
  group.add(vLight);

  return {
    id: "ledger",
    group,
    pickables,
    cameraPos: new THREE.Vector3(0.2, 3.8, 9.2),
    cameraTarget: new THREE.Vector3(0, 1.75, 0),
    accentNum: meta.accentNum,
    update: (t, animate, _s, _h, latestData) => {
      const selIdx = Math.max(0, Math.min(blocks.length - 1, latestData.ledger?.selectedIndex ?? 0));
      blockRefs.forEach((br) => {
        const active = br.idx === selIdx;
        br.mesh.position.y = 1.85 + (active ? 0.32 : 0) + (animate ? Math.sin(t * 1.1 + br.idx * 0.5) * 0.04 : 0);
        (br.ring.material as THREE.MeshBasicMaterial).opacity = active ? 0.98 : 0.25;
        br.ring.scale.setScalar(active ? 1.18 : 1.0);
      });
    },
  };
}

/* =========================================================================
 * 6. INTELLIGENCE ANALYTICS CENTRE (/analytics)
 * Multi-part beveled glass intelligence towers + curved 3D Screening
 * Activity Ribbon (real case timestamps) + segmented Lifecycle Ring!
 * ========================================================================= */
function buildAnalyticsRoom(mats: FacilityMaterialSet, data: FacilityRoomData): BuiltRoom {
  const meta = FACILITY_ROOMS.analytics;
  const group = new THREE.Group();
  group.add(createFacilityRotunda(16.0, mats, meta.accentNum));
  group.add(createCircularDais(6.2, mats, meta.accentNum));

  const towers =
    data.analytics?.towers && data.analytics.towers.length > 0
      ? data.analytics.towers
      : [
          { key: "LOW_RISK", label: "LOW RISK", count: 0, colorHex: "#3B82F6", colorNum: 0x3b82f6 },
          { key: "REQUIRES_REVIEW", label: "REVIEW", count: 0, colorHex: "#FBBF24", colorNum: 0xfbbf24 },
          { key: "SUSPICIOUS", label: "SUSPICIOUS", count: 0, colorHex: "#FB923C", colorNum: 0xfb923c },
          { key: "HIGH_FRAUD_RISK", label: "HIGH RISK", count: 0, colorHex: "#F87171", colorNum: 0xf87171 },
          { key: "INCONCLUSIVE", label: "INCONCLUSIVE", count: 0, colorHex: "#55D6C2", colorNum: 0x55d6c2 },
        ];

  const maxCount = Math.max(1, ...towers.map((tw) => tw.count));
  const pickables: THREE.Object3D[] = [];
  const towerRefs: Array<{ key: string; core: THREE.Mesh; ring: THREE.Mesh }> = [];

  towers.forEach((tw, idx) => {
    const x = (idx - (towers.length - 1) / 2) * 2.15;
    const h = 0.35 + (tw.count / maxCount) * 4.5;

    // Beveled metallic plinth
    const base = new THREE.Mesh(new THREE.CylinderGeometry(0.76, 0.88, 0.22, 6), mats.titaniumMat);
    base.position.set(x, 0.44, 0);
    group.add(base);

    // Translucent outer glass sleeve
    const sleeve = new THREE.Mesh(
      new THREE.CylinderGeometry(0.58, 0.58, h, 8),
      new THREE.MeshPhysicalMaterial({
        color: 0x102540,
        metalness: 0.15,
        roughness: 0.08,
        transparent: true,
        opacity: 0.32,
        clearcoat: 1.0,
        depthWrite: false,
      })
    );
    sleeve.position.set(x, 0.55 + h / 2, 0);
    group.add(sleeve);

    // Glowing inner metric core
    const core = new THREE.Mesh(
      new THREE.CylinderGeometry(0.36, 0.36, Math.max(0.2, h - 0.12), 8),
      new THREE.MeshPhysicalMaterial({
        color: tw.colorNum,
        emissive: tw.colorNum,
        emissiveIntensity: 0.5,
        metalness: 0.35,
        roughness: 0.2,
      })
    );
    core.position.set(x, 0.55 + h / 2, 0);
    stampMeta(core, tw.key, tw.label, `${tw.count} completed case(s)`, new THREE.Vector3(x, 0.55 + h / 2, 0), new THREE.Vector3(0, 1.8, 5.2));
    group.add(core);
    pickables.push(core);

    // Brushed brass cap
    const cap = new THREE.Mesh(new THREE.CylinderGeometry(0.64, 0.62, 0.12, 8), mats.brassMat);
    cap.position.set(x, 0.61 + h, 0);
    group.add(cap);

    const baseRing = new THREE.Mesh(
      new THREE.TorusGeometry(0.92, 0.032, 8, 36),
      new THREE.MeshBasicMaterial({ color: tw.colorNum, transparent: true, opacity: 0.48 })
    );
    baseRing.rotation.x = Math.PI / 2;
    baseRing.position.set(x, 0.36, 0);
    group.add(baseRing);

    const sp = new THREE.Sprite(
      new THREE.SpriteMaterial({
        map: createPlateLabelTexture(tw.label, `${tw.count} CASES`, tw.colorHex),
        transparent: true,
        depthWrite: false,
      })
    );
    sp.position.set(x, 1.15 + h, 0);
    sp.scale.set(1.95, 0.44, 1);
    group.add(sp);

    towerRefs.push({ key: tw.key, core, ring: baseRing });
  });

  // B. Segmented Workflow Lifecycle Ring around the dais perimeter (PENDING / PROCESSING / COMPLETED / FAILED)
  const lifecycle = data.analytics?.lifecycle || [];
  const totalLife = Math.max(1, lifecycle.reduce((a, b) => a + b.count, 0));
  let startArc = 0;
  lifecycle.forEach((seg) => {
    if (seg.count <= 0) return;
    const arc = (seg.count / totalLife) * Math.PI * 2;
    const ringSeg = new THREE.Mesh(
      new THREE.TorusGeometry(5.55, 0.095, 8, 36, Math.max(0.08, arc - 0.06)),
      new THREE.MeshBasicMaterial({ color: seg.colorNum, transparent: true, opacity: 0.85 })
    );
    ringSeg.rotation.x = Math.PI / 2;
    ringSeg.rotation.z = startArc;
    ringSeg.position.y = 0.4;
    group.add(ringSeg);
    startArc += arc;
  });

  // A. Curved 3D Screening Activity Ribbon behind the towers (REAL case timestamps!)
  const tPts = data.analytics?.timelinePoints || [];
  if (tPts.length >= 2) {
    const maxP = Math.max(1, ...tPts.map((p) => p.count));
    const curvePts: THREE.Vector3[] = [];
    tPts.forEach((pt, idx) => {
      const frac = idx / Math.max(tPts.length - 1, 1);
      const ang = -Math.PI * 0.84 + frac * Math.PI * 0.68;
      const r = 6.9;
      const y = 1.65 + (pt.count / maxP) * 2.55;
      const vx = Math.cos(ang) * r;
      const vz = Math.sin(ang) * r;
      curvePts.push(new THREE.Vector3(vx, y, vz));

      const stem = new THREE.Mesh(
        new THREE.CylinderGeometry(0.03, 0.03, y - 0.35, 6),
        new THREE.MeshBasicMaterial({ color: 0x22d3ee, transparent: true, opacity: 0.32 })
      );
      stem.position.set(vx, 0.35 + (y - 0.35) / 2, vz);
      group.add(stem);

      const dot = new THREE.Mesh(new THREE.SphereGeometry(0.11, 10, 10), new THREE.MeshBasicMaterial({ color: 0x22d3ee }));
      dot.position.set(vx, y, vz);
      stampMeta(dot, `ts-${pt.date}`, `Activity: ${pt.date}`, `${pt.count} case(s) recorded`, new THREE.Vector3(vx, y, vz), new THREE.Vector3(0, 1.4, 4.4));
      group.add(dot);
      pickables.push(dot);
    });
    const curve = new THREE.CatmullRomCurve3(curvePts);
    const tube = new THREE.Mesh(
      new THREE.TubeGeometry(curve, Math.max(24, tPts.length * 6), 0.06, 8, false),
      new THREE.MeshBasicMaterial({ color: 0x22d3ee, transparent: true, opacity: 0.88 })
    );
    group.add(tube);
  }

  const meanLabel = data.analytics?.meanScoreLabel || "N/A";
  const totDone = data.analytics?.totalCompleted ?? 0;
  const bTex = createHolographicScreenTexture("LIVE OBSERVATORY", `${totDone} COMPLETED`, `MEAN SCORE: ${meanLabel}`, "#FBBF24");
  const banner = new THREE.Mesh(new THREE.PlaneGeometry(5.6, 1.45), new THREE.MeshBasicMaterial({ map: bTex, transparent: true, side: THREE.FrontSide }));
  banner.position.set(0, 7.05, -6.5);
  group.add(banner);

  const aLight = new THREE.PointLight(0xfbbf24, 52, 26, 1.4);
  aLight.position.set(0, 5.8, 3.5);
  group.add(aLight);

  return {
    id: "analytics",
    group,
    pickables,
    cameraPos: new THREE.Vector3(0, 5.2, 12.2),
    cameraTarget: new THREE.Vector3(0, 2.3, -0.6),
    accentNum: meta.accentNum,
    update: (_t, _a, selectedId, hoveredId) => {
      towerRefs.forEach((tr) => {
        const active = selectedId === tr.key || hoveredId === tr.key;
        (tr.core.material as THREE.MeshPhysicalMaterial).emissiveIntensity = active ? 0.95 : 0.48;
        (tr.ring.material as THREE.MeshBasicMaterial).opacity = active ? 0.98 : 0.42;
      });
    },
  };
}

/* =========================================================================
 * 7. INVESTIGATION OPERATIONS ROOM (/history & /audit)
 * Every blade is a REAL high-DPI textured evidence panel (ID, title/action,
 * timestamp, status bar, classification) — zero blank colored rectangles!
 * ========================================================================= */
function buildTimelineRoom(mats: FacilityMaterialSet, data: FacilityRoomData): BuiltRoom {
  const td = data.timeline;
  const group = new THREE.Group();
  const isAudit = td?.variant === "audit";
  const accent = isAudit ? 0x22d3ee : 0xd6b36a;
  group.add(createFacilityRotunda(16.8, mats, accent));
  group.add(createCircularDais(2.5, mats, accent));

  const events = (td?.events || []).slice(0, 18);
  const pickables: THREE.Object3D[] = [];
  const bladeRefs: Array<{ idx: number; node: THREE.Group; ring: THREE.Mesh }> = [];

  const arcRadius = 7.6;
  const arcSpine = new THREE.Mesh(
    new THREE.TorusGeometry(arcRadius, 0.08, 10, 96, Math.PI * 1.15),
    mats.brassMat
  );
  arcSpine.rotation.x = Math.PI / 2;
  arcSpine.rotation.z = Math.PI * 0.92;
  arcSpine.position.y = 0.25;
  group.add(arcSpine);

  events.forEach((ev, idx) => {
    const frac = events.length > 1 ? idx / (events.length - 1) : 0.5;
    const ang = -Math.PI * 0.92 + frac * Math.PI * 0.84;
    const x = Math.cos(ang) * arcRadius;
    const z = Math.sin(ang) * arcRadius;
    const colHex =
      ev.tone === "success" ? "#22C55E" : ev.tone === "warning" ? "#FBBF24" : ev.tone === "error" ? "#F87171" : ev.tone === "info" ? "#22D3EE" : "#94A3B8";
    const colNum =
      ev.tone === "success" ? 0x22c55e : ev.tone === "warning" ? 0xfbbf24 : ev.tone === "error" ? 0xf87171 : ev.tone === "info" ? 0x22d3ee : 0x94a3b8;

    const h = 1.6 + (idx % 2) * 0.52;
    const post = new THREE.Mesh(new THREE.CylinderGeometry(0.06, 0.09, h, 10), mats.titaniumMat);
    post.position.set(x, h / 2 + 0.15, z);
    group.add(post);

    const bladeGrp = new THREE.Group();
    bladeGrp.position.set(x, h + 0.65, z);
    bladeGrp.lookAt(0, bladeGrp.position.y, 0);

    const backing = new THREE.Mesh(new THREE.BoxGeometry(1.12, 1.32, 0.08), mats.obsidianMetalMat);
    bladeGrp.add(backing);

    const tex = createTimelineBladeTexture(
      ev.label,
      ev.subLabel,
      ev.meta || "",
      ev.statusLabel || ev.classification || ev.tone.toUpperCase(),
      colHex
    );
    const front = new THREE.Mesh(
      new THREE.PlaneGeometry(1.06, 1.24),
      new THREE.MeshBasicMaterial({ map: tex, transparent: true, side: THREE.FrontSide })
    );
    front.position.z = 0.045;
    const focus = new THREE.Vector3(x, h + 0.65, z);
    const outDir = new THREE.Vector3(x, 0, z).normalize().multiplyScalar(-3.8);
    outDir.y = 0.6;
    stampMeta(front, String(idx), ev.label, `${ev.subLabel} • ${ev.meta || ""}`, focus, outDir);
    stampMeta(backing, String(idx), ev.label, `${ev.subLabel} • ${ev.meta || ""}`, focus, outDir);
    bladeGrp.add(front);
    group.add(bladeGrp);
    pickables.push(front, backing);

    const ring = new THREE.Mesh(
      new THREE.TorusGeometry(0.56, 0.028, 8, 28),
      new THREE.MeshBasicMaterial({ color: colNum, transparent: true, opacity: 0.38 })
    );
    ring.rotation.x = Math.PI / 2;
    ring.position.set(x, 0.05, z);
    group.add(ring);

    bladeRefs.push({ idx, node: bladeGrp, ring });
  });

  const centerLabel = isAudit ? "HMAC AUDIT ARCHIVE" : "CASE ARCHIVE HALL";
  const centerSub = isAudit ? (td?.chainValid === true ? "CHAIN VERIFIED" : td?.chainValid === false ? "INTEGRITY ALERT" : "READY TO VERIFY") : `${events.length} RECENT SHOWN`;
  const cTex = createHolographicScreenTexture("OPERATIONS ROOM", centerLabel, centerSub, isAudit ? "#22D3EE" : "#D6B36A");
  const cPanel = new THREE.Mesh(new THREE.PlaneGeometry(4.2, 1.8), new THREE.MeshBasicMaterial({ map: cTex, transparent: true, side: THREE.FrontSide }));
  cPanel.position.set(0, 3.0, 0);
  group.add(cPanel);

  const tlLight = new THREE.PointLight(accent, 48, 28, 1.4);
  tlLight.position.set(0, 5.2, 3);
  group.add(tlLight);

  return {
    id: "timeline",
    group,
    pickables,
    cameraPos: new THREE.Vector3(0, 5.0, 11.4),
    cameraTarget: new THREE.Vector3(0, 2.0, -2.5),
    accentNum: accent,
    update: (_t, _a, _s, _h, latestData) => {
      const selIdx = latestData.timeline?.selectedIndex ?? 0;
      bladeRefs.forEach((br) => {
        const active = br.idx === selIdx;
        br.node.scale.setScalar(active ? 1.24 : 1.0);
        (br.ring.material as THREE.MeshBasicMaterial).opacity = active ? 0.98 : 0.32;
      });
    },
  };
}

/* =========================================================================
 * 8. SECURITY ADMINISTRATION CENTRE (/settings)
 * Articulated multi-component Security Turbine Core flanked by 6 console stations.
 * ========================================================================= */
function buildSettingsRoom(mats: FacilityMaterialSet, data: FacilityRoomData): BuiltRoom {
  const meta = FACILITY_ROOMS.settings;
  const sd = data.settings;
  const mfaOn = Boolean(sd?.mfaEnabled);
  const coreCol = mfaOn ? 0x22c55e : 0xd6b36a;
  const group = new THREE.Group();
  group.add(createFacilityRotunda(15.5, mats, coreCol));
  group.add(createCircularDais(3.2, mats, coreCol));

  // Articulated Security Turbine Mechanism (replaces simple dodecahedron!)
  const mechGroup = new THREE.Group();
  mechGroup.position.y = 2.75;
  group.add(mechGroup);

  const reactor = new THREE.Mesh(
    new THREE.SphereGeometry(0.76, 24, 24),
    new THREE.MeshPhysicalMaterial({ color: coreCol, emissive: coreCol, emissiveIntensity: 0.36, metalness: 0.45, roughness: 0.24, clearcoat: 0.9 })
  );
  mechGroup.add(reactor);

  const collar = new THREE.Mesh(new THREE.TorusGeometry(1.18, 0.11, 10, 8), mats.brassMat);
  mechGroup.add(collar);

  const lockRing1 = new THREE.Mesh(new THREE.TorusGeometry(1.75, 0.065, 12, 72), mats.titaniumMat);
  mechGroup.add(lockRing1);
  const lockRing2 = new THREE.Mesh(new THREE.TorusGeometry(2.2, 0.048, 10, 72), mats.brassMat);
  mechGroup.add(lockRing2);
  const lockRing3 = new THREE.Mesh(
    new THREE.TorusGeometry(2.58, 0.025, 8, 72),
    new THREE.MeshBasicMaterial({ color: coreCol, transparent: true, opacity: 0.7 })
  );
  lockRing3.rotation.x = Math.PI / 2;
  mechGroup.add(lockRing3);

  // 6 Radial armored shield fins around the turbine collar
  const finGroup = new THREE.Group();
  for (let i = 0; i < 6; i++) {
    const a = (i / 6) * Math.PI * 2;
    const fin = new THREE.Mesh(new THREE.BoxGeometry(0.18, 0.78, 0.54), mats.obsidianMetalMat);
    fin.position.set(Math.cos(a) * 1.15, 0, Math.sin(a) * 1.15);
    fin.lookAt(0, 0, 0);
    finGroup.add(fin);
    const edge = new THREE.Mesh(new THREE.BoxGeometry(0.05, 0.66, 0.06), new THREE.MeshBasicMaterial({ color: coreCol }));
    edge.position.set(Math.cos(a) * 1.4, 0, Math.sin(a) * 1.4);
    edge.lookAt(0, 0, 0);
    finGroup.add(edge);
  }
  mechGroup.add(finGroup);

  stampMeta(reactor, "mfa", "Security Operations Core", mfaOn ? "TOTP MFA ENROLLED" : "MFA NOT ENROLLED • Click to jump", new THREE.Vector3(0, 2.75, 0), new THREE.Vector3(0, 1.5, 5.2));

  const stations =
    sd?.stations && sd.stations.length > 0
      ? sd.stations
      : [
          { id: "auth", label: "Authentication", shortLabel: "AUTH", statusText: "ACTIVE", ok: true },
          { id: "mfa", label: "TOTP MFA", shortLabel: "MFA", statusText: mfaOn ? "ENROLLED" : "NOT SET", ok: mfaOn },
          { id: "password", label: "Password Policy", shortLabel: "PASSWORD", statusText: "MIN 12B", ok: true },
          { id: "sessions", label: "Session Control", shortLabel: "SESSIONS", statusText: "ROTATING", ok: true },
          { id: "policy", label: "Thresholds & Retention", shortLabel: "POLICY", statusText: "CONFIG", ok: true },
          { id: "capabilities", label: "Runtime Capabilities", shortLabel: "RUNTIME", statusText: "STATUS", ok: true },
        ];

  const pickables: THREE.Object3D[] = [reactor];
  const stRefs: Array<{ id: string; beaconRing: THREE.Mesh }> = [];
  const radius = 6.9;

  stations.forEach((st, idx) => {
    const ang = -Math.PI * 0.85 + (idx / Math.max(stations.length - 1, 1)) * Math.PI * 0.7;
    const x = Math.cos(ang) * radius;
    const z = Math.sin(ang) * radius;
    const colHex = st.ok ? "#22C55E" : "#FBBF24";
    const colNum = st.ok ? 0x22c55e : 0xfbbf24;
    const built = createConsoleStation({
      id: st.id,
      kicker: `STATION 0${idx + 1}`,
      title: st.shortLabel,
      metric: st.statusText,
      accentHex: colHex,
      accentNum: colNum,
      mats,
    });
    built.group.position.set(x, 0, z);
    built.group.lookAt(0, 0, 0);
    group.add(built.group);

    const focus = new THREE.Vector3(x, 1.8, z);
    const outDir = new THREE.Vector3(x, 0, z).normalize().multiplyScalar(-4.2);
    outDir.y = 1.0;
    stampMeta(built.hitTarget, st.id, st.label, `${st.statusText} • Click to inspect`, focus, outDir);
    stampMeta(built.screenMesh, st.id, st.label, `${st.statusText} • Click to inspect`, focus, outDir);
    pickables.push(built.hitTarget, built.screenMesh);
    stRefs.push({ id: st.id, beaconRing: built.beaconRing });
    addFloorConduit(group, new THREE.Vector3(0, 0, 0), new THREE.Vector3(x, 0, z), colNum, 0.5);
  });

  const sLight = new THREE.PointLight(coreCol, 36, 26, 1.4);
  sLight.position.set(0, 5.2, 2.8);
  group.add(sLight);

  return {
    id: "settings",
    group,
    pickables,
    cameraPos: new THREE.Vector3(0, 5.0, 11.4),
    cameraTarget: new THREE.Vector3(0, 2.1, -1.0),
    accentNum: meta.accentNum,
    update: (t, animate, selectedId, hoveredId) => {
      if (animate) {
        finGroup.rotation.y = t * 0.28;
        collar.rotation.z = -t * 0.35;
        lockRing1.rotation.set(t * 0.32, t * 0.42, 0);
        lockRing2.rotation.set(-t * 0.25, t * 0.22, 0.45);
        lockRing3.rotation.z = t * 0.18;
      }
      stRefs.forEach((sr) => {
        const active = sr.id === selectedId;
        const hov = sr.id === hoveredId;
        (sr.beaconRing.material as THREE.MeshBasicMaterial).opacity = active ? 0.98 : hov ? 0.78 : 0.38;
        sr.beaconRing.scale.setScalar(active ? 1.2 : hov ? 1.08 : 1.0);
      });
    },
  };
}

export function buildFacilityRoom(
  id: FacilityRoomId,
  mats: FacilityMaterialSet,
  data: FacilityRoomData
): BuiltRoom {
  switch (id) {
    case "command":
      return buildCommandRoom(mats, data);
    case "screening":
      return buildScreeningRoom(mats, data);
    case "forensics":
      return buildForensicsRoom(mats, data);
    case "verify":
      return buildVerifyRoom(mats, data);
    case "ledger":
      return buildLedgerRoom(mats, data);
    case "analytics":
      return buildAnalyticsRoom(mats, data);
    case "timeline":
      return buildTimelineRoom(mats, data);
    case "settings":
      return buildSettingsRoom(mats, data);
  }
}
