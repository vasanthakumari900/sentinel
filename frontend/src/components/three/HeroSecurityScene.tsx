"use client";

import React, { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import {
  AURELION_PALETTE,
  disposeObject3D,
  getPreferredPower,
  getSafePixelRatio,
  isWebGLAvailable,
} from "./webglSupport";
import {
  createIdentityCardBackTexture,
  createIdentityCardTexture,
  createIntegrityMeshTexture,
  createMrzZoneTexture,
  createOcrOverlayTexture,
  createParticleSpriteTexture,
} from "./documentTextures";
import { createBackdropGlowTexture, createStudioEnvironment } from "./studioEnvironment";
import { SceneFallback } from "./SceneFallback";
import { usePrefersReducedMotion } from "./usePrefersReducedMotion";

export type LayerMode = "assembled" | "exploded" | "ocr" | "mrz" | "integrity";

interface HeroSecuritySceneProps {
  layerMode: LayerMode;
  onWebGLStatusChange?: (ready: boolean) => void;
}

const LAYER_TARGETS: Record<
  LayerMode,
  { ocrZ: number; mrzZ: number; intZ: number; ocrOpacity: number; mrzOpacity: number; intOpacity: number }
> = {
  assembled: { ocrZ: 0.14, mrzZ: 0.24, intZ: 0.34, ocrOpacity: 0.24, mrzOpacity: 0.18, intOpacity: 0.2 },
  exploded: { ocrZ: 0.5, mrzZ: 0.92, intZ: 1.32, ocrOpacity: 0.86, mrzOpacity: 0.84, intOpacity: 0.82 },
  ocr: { ocrZ: 0.72, mrzZ: 0.2, intZ: 0.28, ocrOpacity: 0.96, mrzOpacity: 0.12, intOpacity: 0.12 },
  mrz: { ocrZ: 0.2, mrzZ: 0.76, intZ: 0.28, ocrOpacity: 0.14, mrzOpacity: 0.96, intOpacity: 0.14 },
  integrity: { ocrZ: 0.2, mrzZ: 0.28, intZ: 0.82, ocrOpacity: 0.14, mrzOpacity: 0.14, intOpacity: 0.96 },
};

function createRoundedCardShape(width: number, height: number, radius: number): THREE.Shape {
  const s = new THREE.Shape();
  const hw = width / 2;
  const hh = height / 2;
  s.moveTo(-hw + radius, -hh);
  s.lineTo(hw - radius, -hh);
  s.quadraticCurveTo(hw, -hh, hw, -hh + radius);
  s.lineTo(hw, hh - radius);
  s.quadraticCurveTo(hw, hh, hw - radius, hh);
  s.lineTo(-hw + radius, hh);
  s.quadraticCurveTo(-hw, hh, -hw, hh - radius);
  s.lineTo(-hw, -hh + radius);
  s.quadraticCurveTo(-hw, -hh, -hw + radius, -hh);
  return s;
}

function createSecurityShieldShape(): THREE.Shape {
  const s = new THREE.Shape();
  s.moveTo(0, 0.42);
  s.lineTo(0.32, 0.28);
  s.lineTo(0.28, -0.06);
  s.quadraticCurveTo(0.2, -0.28, 0, -0.4);
  s.quadraticCurveTo(-0.2, -0.28, -0.28, -0.06);
  s.lineTo(-0.32, 0.28);
  s.closePath();
  return s;
}

export default function HeroSecurityScene({
  layerMode,
  onWebGLStatusChange,
}: HeroSecuritySceneProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const layerModeRef = useRef<LayerMode>(layerMode);
  const redrawRef = useRef<(() => void) | null>(null);
  const [fallbackReason, setFallbackReason] = useState<"none" | "unavailable" | "lost">("none");
  const reducedMotion = usePrefersReducedMotion();
  const reducedMotionRef = useRef(reducedMotion);

  useEffect(() => {
    layerModeRef.current = layerMode;
    redrawRef.current?.();
  }, [layerMode]);

  useEffect(() => {
    reducedMotionRef.current = reducedMotion;
    redrawRef.current?.();
  }, [reducedMotion]);

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    if (!isWebGLAvailable()) {
      Promise.resolve().then(() => {
        setFallbackReason("unavailable");
        onWebGLStatusChange?.(false);
      });
      return;
    }

    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({
        antialias: true,
        alpha: true,
        powerPreference: getPreferredPower(),
      });
    } catch {
      Promise.resolve().then(() => {
        setFallbackReason("unavailable");
        onWebGLStatusChange?.(false);
      });
      return;
    }

    const width = Math.max(container.clientWidth, 300);
    const height = Math.max(container.clientHeight, 260);
    const isNarrow = width < 480;
    renderer.setPixelRatio(getSafePixelRatio());
    renderer.setSize(width, height, false);
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.34;
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.domElement.style.width = "100%";
    renderer.domElement.style.height = "100%";
    renderer.domElement.style.display = "block";
    renderer.domElement.setAttribute("aria-hidden", "true");
    renderer.domElement.setAttribute("role", "presentation");

    container.appendChild(renderer.domElement);
    Promise.resolve().then(() => onWebGLStatusChange?.(true));

    const maxAnisotropy = renderer.capabilities.getMaxAnisotropy();

    const scene = new THREE.Scene();
    const envTarget = createStudioEnvironment(renderer);
    scene.environment = envTarget.texture;

    const camera = new THREE.PerspectiveCamera(isNarrow ? 38 : 35, width / height, 0.1, 60);
    camera.position.set(isNarrow ? 0.04 : 0.18, isNarrow ? 0.1 : 0.24, isNarrow ? 7.0 : 9.15);

    // Calibrated cinematic 3-point + hemisphere studio rig
    scene.add(new THREE.HemisphereLight(0xbef2ff, 0x183254, 1.42));

    const keyLight = new THREE.DirectionalLight(0xf0f9ff, 2.45);
    keyLight.position.set(4.5, 5.5, 6.8);
    scene.add(keyLight);

    const cyanRim = new THREE.PointLight(AURELION_PALETTE.cyanBright, 24, 22, 1.6);
    cyanRim.position.set(-4.2, 2.3, 2.8);
    scene.add(cyanRim);

    const blueFill = new THREE.PointLight(AURELION_PALETTE.electricSoft, 18, 22, 1.65);
    blueFill.position.set(4.0, -2.2, 3.2);
    scene.add(blueFill);

    const goldAccent = new THREE.PointLight(AURELION_PALETTE.goldSoft, 18, 18, 1.65);
    goldAccent.position.set(2.2, 3.4, -1.6);
    scene.add(goldAccent);

    // Atmospheric radial glow halo behind card for clear OLED / mobile figure-ground separation
    const glowTex = createBackdropGlowTexture(
      "rgba(14, 165, 233, 0.36)",
      "rgba(59, 130, 246, 0.18)",
      "rgba(240, 217, 163, 0.22)"
    );
    const haloGeo = new THREE.PlaneGeometry(11.2, 8.2);
    const haloMat = new THREE.MeshBasicMaterial({
      map: glowTex,
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
    });
    const haloPlane = new THREE.Mesh(haloGeo, haloMat);
    haloPlane.position.set(0, 0, -2.6);
    scene.add(haloPlane);

    const worldGroup = new THREE.Group();
    scene.add(worldGroup);

    const cardAssembly = new THREE.Group();
    cardAssembly.rotation.set(-0.14, -0.34, 0.04);
    worldGroup.add(cardAssembly);

    // Card dimensions (ISO/IEC 7810 ID-1 ratio ≈ 1.586)
    const CARD_W = 4.35;
    const CARD_H = 2.74;
    const CARD_DEPTH = 0.095;
    const CARD_R = 0.2;

    // 1. Beveled floating titanium-navy card slab
    const cardShape = createRoundedCardShape(CARD_W, CARD_H, CARD_R);
    const slabGeo = new THREE.ExtrudeGeometry(cardShape, {
      depth: CARD_DEPTH,
      bevelEnabled: true,
      bevelThickness: 0.024,
      bevelSize: 0.02,
      bevelSegments: 4,
      curveSegments: 16,
    });
    slabGeo.center();

    const slabMat = new THREE.MeshPhysicalMaterial({
      color: 0x1b3352,
      metalness: 0.68,
      roughness: 0.22,
      clearcoat: 0.85,
      clearcoatRoughness: 0.12,
      reflectivity: 0.94,
      envMapIntensity: 1.48,
    });
    const slabMesh = new THREE.Mesh(slabGeo, slabMat);
    cardAssembly.add(slabMesh);

    // Metallic rim frame edge
    const edgeGeo = new THREE.EdgesGeometry(slabGeo, 24);
    const edgeMat = new THREE.LineBasicMaterial({
      color: AURELION_PALETTE.goldSoft,
      transparent: true,
      opacity: 0.78,
    });
    cardAssembly.add(new THREE.LineSegments(edgeGeo, edgeMat));

    // Front specimen texture plate
    const frontTex = createIdentityCardTexture(maxAnisotropy);
    const faceGeo = new THREE.PlaneGeometry(CARD_W - 0.08, CARD_H - 0.08);
    const frontMat = new THREE.MeshStandardMaterial({
      map: frontTex,
      roughness: 0.26,
      metalness: 0.18,
      emissive: new THREE.Color(0x134264),
      emissiveMap: frontTex,
      emissiveIntensity: 0.58,
      envMapIntensity: 1.12,
    });
    const frontPlate = new THREE.Mesh(faceGeo, frontMat);
    frontPlate.position.z = CARD_DEPTH / 2 + 0.028;
    cardAssembly.add(frontPlate);

    // Rear brushed backplate
    const backTex = createIdentityCardBackTexture(maxAnisotropy);
    const backMat = new THREE.MeshStandardMaterial({
      map: backTex,
      roughness: 0.32,
      metalness: 0.34,
      emissive: new THREE.Color(0x0c2c44),
      emissiveMap: backTex,
      emissiveIntensity: 0.38,
      envMapIntensity: 1.15,
    });
    const backPlate = new THREE.Mesh(faceGeo, backMat);
    backPlate.rotation.y = Math.PI;
    backPlate.position.z = -(CARD_DEPTH / 2 + 0.028);
    cardAssembly.add(backPlate);

    // Embossed champagne-gold EMV chip sitting accurately above chip slot
    const chipGeo = new THREE.BoxGeometry(0.46, 0.34, 0.026);
    const chipMat = new THREE.MeshStandardMaterial({
      color: AURELION_PALETTE.goldSoft,
      metalness: 0.88,
      roughness: 0.16,
      emissive: 0x6b4b12,
      emissiveIntensity: 0.36,
      envMapIntensity: 1.6,
    });
    const chipMesh = new THREE.Mesh(chipGeo, chipMat);
    chipMesh.position.set(-0.58, 0.61, CARD_DEPTH / 2 + 0.04);
    cardAssembly.add(chipMesh);

    const chipLineGeo = new THREE.EdgesGeometry(chipGeo);
    const chipLineMat = new THREE.LineBasicMaterial({
      color: AURELION_PALETTE.goldSoft,
      transparent: true,
      opacity: 0.72,
    });
    const chipOutline = new THREE.LineSegments(chipLineGeo, chipLineMat);
    chipOutline.position.copy(chipMesh.position);
    cardAssembly.add(chipOutline);

    // Fresnel holographic sheen shell on front face (custom GLSL — zero eval!)
    const sheenUniforms = {
      uTime: { value: 0 },
    };
    const sheenMat = new THREE.ShaderMaterial({
      uniforms: sheenUniforms,
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
      vertexShader: `
        varying vec2 vUv;
        varying vec3 vNormal;
        varying vec3 vViewPos;
        void main() {
          vUv = uv;
          vec4 mvPos = modelViewMatrix * vec4(position, 1.0);
          vViewPos = -mvPos.xyz;
          vNormal = normalize(normalMatrix * normal);
          gl_Position = projectionMatrix * mvPos;
        }
      `,
      fragmentShader: `
        uniform float uTime;
        varying vec2 vUv;
        varying vec3 vNormal;
        varying vec3 vViewPos;
        void main() {
          float fresnel = pow(1.0 - max(dot(normalize(vNormal), normalize(vViewPos)), 0.0), 2.6);
          float band = smoothstep(0.0, 0.09, abs(fract(vUv.x * 0.55 + vUv.y * 0.35 - uTime * 0.07) - 0.5));
          float glint = (1.0 - band) * 0.22;
          vec3 col = mix(vec3(0.024, 0.714, 0.831), vec3(0.231, 0.510, 0.965), vUv.x);
          col = mix(col, vec3(0.839, 0.702, 0.416), vUv.y * 0.35);
          float alpha = fresnel * 0.28 + glint;
          gl_FragColor = vec4(col, alpha);
        }
      `,
    });
    const sheenMesh = new THREE.Mesh(faceGeo, sheenMat);
    sheenMesh.position.z = CARD_DEPTH / 2 + 0.036;
    cardAssembly.add(sheenMesh);

    // 2. Optical cyan scan bar plane sweeping subtly across card face
    const scanGeo = new THREE.PlaneGeometry(CARD_W + 0.08, 0.16);
    const scanMat = new THREE.ShaderMaterial({
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
      vertexShader: `
        varying vec2 vUv;
        void main() {
          vUv = uv;
          gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
        }
      `,
      fragmentShader: `
        varying vec2 vUv;
        void main() {
          float edgeY = sin(vUv.y * 3.14159265);
          float core = pow(edgeY, 6.0);
          float fadeX = smoothstep(0.0, 0.12, vUv.x) * smoothstep(1.0, 0.88, vUv.x);
          vec3 col = mix(vec3(0.024, 0.714, 0.831), vec3(0.88, 0.98, 1.0), core);
          gl_FragColor = vec4(col, (edgeY * 0.26 + core * 0.72) * fadeX);
        }
      `,
    });
    const scanPlane = new THREE.Mesh(scanGeo, scanMat);
    scanPlane.position.z = CARD_DEPTH / 2 + 0.06;
    cardAssembly.add(scanPlane);

    // 3. Interactive Holographic Layers (02 OCR, 03 MRZ/QR, 04 Integrity Mesh)
    const makeHoloLayer = (tex: THREE.CanvasTexture, rimColor: number, initZ: number, initOpacity: number) => {
      const group = new THREE.Group();
      group.position.z = initZ;

      const mat = new THREE.MeshBasicMaterial({
        map: tex,
        transparent: true,
        opacity: initOpacity,
        depthWrite: false,
        side: THREE.DoubleSide,
      });
      const mesh = new THREE.Mesh(faceGeo, mat);
      group.add(mesh);

      const tmpPlane = new THREE.PlaneGeometry(CARD_W - 0.02, CARD_H - 0.02);
      const frameGeo = new THREE.EdgesGeometry(tmpPlane);
      tmpPlane.dispose();
      const frameMat = new THREE.LineBasicMaterial({
        color: rimColor,
        transparent: true,
        opacity: Math.min(initOpacity * 0.85, 0.75),
      });
      const frame = new THREE.LineSegments(frameGeo, frameMat);
      group.add(frame);

      cardAssembly.add(group);
      return { group, mat, frameMat };
    };

    const ocrLayer = makeHoloLayer(createOcrOverlayTexture(maxAnisotropy), AURELION_PALETTE.cyanBright, 0.14, 0.24);
    const mrzLayer = makeHoloLayer(createMrzZoneTexture(maxAnisotropy), AURELION_PALETTE.electricSoft, 0.24, 0.18);
    const intLayer = makeHoloLayer(createIntegrityMeshTexture(maxAnisotropy), AURELION_PALETTE.gold, 0.34, 0.2);

    // Dynamic corner tether lines uniting floating layers back to card slab
    const corners: [number, number][] = [
      [-CARD_W / 2 + 0.06, -CARD_H / 2 + 0.06],
      [CARD_W / 2 - 0.06, -CARD_H / 2 + 0.06],
      [CARD_W / 2 - 0.06, CARD_H / 2 - 0.06],
      [-CARD_W / 2 + 0.06, CARD_H / 2 - 0.06],
    ];
    const tetherPositions = new Float32Array(corners.length * 2 * 3);
    const tetherGeo = new THREE.BufferGeometry();
    tetherGeo.setAttribute("position", new THREE.BufferAttribute(tetherPositions, 3));
    const tetherMat = new THREE.LineBasicMaterial({
      color: AURELION_PALETTE.cyanBright,
      transparent: true,
      opacity: 0.28,
    });
    const tetherLines = new THREE.LineSegments(tetherGeo, tetherMat);
    cardAssembly.add(tetherLines);

    // Floating 3D chamfered security shield crest (champagne gold rim + cyan glass core)
    const shieldShape = createSecurityShieldShape();
    const shieldGeo = new THREE.ExtrudeGeometry(shieldShape, {
      depth: 0.06,
      bevelEnabled: true,
      bevelThickness: 0.018,
      bevelSize: 0.014,
      bevelSegments: 2,
    });
    shieldGeo.center();
    const shieldGroup = new THREE.Group();
    shieldGroup.position.set(2.42, 1.54, 0.72);
    shieldGroup.scale.setScalar(0.82);

    const shieldMat = new THREE.MeshPhysicalMaterial({
      color: 0x0e2a45,
      metalness: 0.65,
      roughness: 0.16,
      transmission: 0,
      transparent: true,
      opacity: 0.86,
      clearcoat: 1,
      envMapIntensity: 1.4,
      emissive: AURELION_PALETTE.cyan,
      emissiveIntensity: 0.18,
    });
    shieldGroup.add(new THREE.Mesh(shieldGeo, shieldMat));

    const shieldEdgeGeo = new THREE.EdgesGeometry(shieldGeo, 20);
    const shieldEdgeMat = new THREE.LineBasicMaterial({
      color: AURELION_PALETTE.goldSoft,
      transparent: true,
      opacity: 0.9,
    });
    shieldGroup.add(new THREE.LineSegments(shieldEdgeGeo, shieldEdgeMat));

    const shieldCoreGeo = new THREE.OctahedronGeometry(0.11, 0);
    const shieldCoreMat = new THREE.MeshStandardMaterial({
      color: AURELION_PALETTE.cyanBright,
      emissive: AURELION_PALETTE.cyanBright,
      emissiveIntensity: 0.65,
      metalness: 0.3,
      roughness: 0.2,
    });
    const shieldCore = new THREE.Mesh(shieldCoreGeo, shieldCoreMat);
    shieldCore.position.z = 0.075;
    shieldGroup.add(shieldCore);
    worldGroup.add(shieldGroup);

    // 4. Precision 3D Orbital Security Reticle & Geodesic Shell
    const orbitGroup = new THREE.Group();
    worldGroup.add(orbitGroup);

    const outerRingGeo = new THREE.TorusGeometry(3.38, 0.015, 12, 128);
    const outerRingMat = new THREE.MeshBasicMaterial({
      color: AURELION_PALETTE.cyanBright,
      transparent: true,
      opacity: 0.44,
    });
    const outerRing = new THREE.Mesh(outerRingGeo, outerRingMat);
    outerRing.rotation.set(1.18, 0.22, 0);
    orbitGroup.add(outerRing);

    const midRingGeo = new THREE.TorusGeometry(2.96, 0.01, 8, 96);
    const midRingMat = new THREE.MeshBasicMaterial({
      color: AURELION_PALETTE.goldSoft,
      transparent: true,
      opacity: 0.36,
    });
    const midRing = new THREE.Mesh(midRingGeo, midRingMat);
    midRing.rotation.set(1.42, -0.35, 0.4);
    orbitGroup.add(midRing);

    // Subtle wireframe icosahedron security cage deep behind document
    const cageGeo = new THREE.IcosahedronGeometry(3.85, 1);
    const cageEdges = new THREE.EdgesGeometry(cageGeo);
    const cageMat = new THREE.LineBasicMaterial({
      color: AURELION_PALETTE.electric,
      transparent: true,
      opacity: 0.09,
    });
    const cage = new THREE.LineSegments(cageEdges, cageMat);
    cage.position.z = -1.6;
    orbitGroup.add(cage);
    cageGeo.dispose();

    // Precision tick nodes on outer ring
    const tickMat = new THREE.MeshBasicMaterial({
      color: AURELION_PALETTE.cyanBright,
      transparent: true,
      opacity: 0.72,
    });
    const tickGeo = new THREE.OctahedronGeometry(0.055, 0);
    for (let i = 0; i < 6; i += 1) {
      const a = (i / 6) * Math.PI * 2;
      const node = new THREE.Mesh(tickGeo, tickMat);
      node.position.set(Math.cos(a) * 3.38, Math.sin(a) * 3.38, 0);
      outerRing.add(node);
    }

    // 5. Subtle Cryptographic Particle Network (nodes + constellation edges)
    const isCompact = width < 640;
    const nodeCount = isCompact ? 30 : 72;
    const basePositions = new Float32Array(nodeCount * 3);
    const livePositions = new Float32Array(nodeCount * 3);
    const velocities = new Float32Array(nodeCount * 3);

    for (let i = 0; i < nodeCount; i += 1) {
      const seed = i + 1;
      const rx = Math.sin(seed * 12.9898) * 43758.5453;
      const ry = Math.sin(seed * 78.233) * 43758.5453;
      const rz = Math.sin(seed * 39.425) * 43758.5453;
      const fracX = rx - Math.floor(rx);
      const fracY = ry - Math.floor(ry);
      const fracZ = rz - Math.floor(rz);

      const x = (fracX - 0.5) * 11.4;
      const y = (fracY - 0.5) * 7.2;
      const z = (fracZ - 0.5) * 4.8 - 1.5;

      basePositions[i * 3] = x;
      basePositions[i * 3 + 1] = y;
      basePositions[i * 3 + 2] = z;
      livePositions[i * 3] = x;
      livePositions[i * 3 + 1] = y;
      livePositions[i * 3 + 2] = z;

      velocities[i * 3] = (Math.sin(seed * 1.7) * 0.28 + 0.1) * 0.22;
      velocities[i * 3 + 1] = (Math.cos(seed * 2.3) * 0.28 + 0.08) * 0.18;
      velocities[i * 3 + 2] = Math.sin(seed * 3.1) * 0.12;
    }

    const particleGeo = new THREE.BufferGeometry();
    particleGeo.setAttribute("position", new THREE.BufferAttribute(livePositions, 3));
    const spriteTex = createParticleSpriteTexture();
    const particleMat = new THREE.PointsMaterial({
      color: AURELION_PALETTE.cyanBright,
      size: isCompact ? 0.16 : 0.18,
      map: spriteTex,
      transparent: true,
      opacity: 0.72,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
    });
    const particles = new THREE.Points(particleGeo, particleMat);
    worldGroup.add(particles);

    // Max connections capped for steady 60fps
    const maxSegments = isCompact ? 90 : 180;
    const netPositions = new Float32Array(maxSegments * 2 * 3);
    const netGeo = new THREE.BufferGeometry();
    netGeo.setAttribute("position", new THREE.BufferAttribute(netPositions, 3));
    netGeo.setDrawRange(0, 0);
    const netMat = new THREE.LineBasicMaterial({
      color: AURELION_PALETTE.electricSoft,
      transparent: true,
      opacity: 0.22,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
    });
    const netLines = new THREE.LineSegments(netGeo, netMat);
    worldGroup.add(netLines);

    // Pointer interaction (smooth parallax + drag-to-tilt, never hijacks vertical scroll)
    let pointerX = 0;
    let pointerY = 0;
    let dragActive = false;
    let dragLastX = 0;
    let dragLastY = 0;
    let userYaw = 0;
    let userPitch = 0;
    let smoothYaw = -0.34;
    let smoothPitch = -0.14;

    const onPointerMove = (e: PointerEvent) => {
      const rect = renderer.domElement.getBoundingClientRect();
      if (rect.width === 0 || rect.height === 0) return;
      pointerX = ((e.clientX - rect.left) / rect.width - 0.5) * 2;
      pointerY = ((e.clientY - rect.top) / rect.height - 0.5) * 2;
      if (dragActive) {
        userYaw += (e.clientX - dragLastX) * 0.008;
        userPitch += (e.clientY - dragLastY) * 0.006;
        userYaw = THREE.MathUtils.clamp(userYaw, -1.1, 1.1);
        userPitch = THREE.MathUtils.clamp(userPitch, -0.55, 0.55);
        dragLastX = e.clientX;
        dragLastY = e.clientY;
      }
    };

    const onPointerDown = (e: PointerEvent) => {
      dragActive = true;
      dragLastX = e.clientX;
      dragLastY = e.clientY;
      renderer.domElement.style.cursor = "grabbing";
    };

    const onPointerUp = () => {
      dragActive = false;
      renderer.domElement.style.cursor = "grab";
    };

    const onPointerLeave = () => {
      dragActive = false;
      pointerX = 0;
      pointerY = 0;
      renderer.domElement.style.cursor = "grab";
    };

    renderer.domElement.style.cursor = "grab";
    renderer.domElement.addEventListener("pointermove", onPointerMove);
    renderer.domElement.addEventListener("pointerdown", onPointerDown);
    window.addEventListener("pointerup", onPointerUp);
    renderer.domElement.addEventListener("pointerleave", onPointerLeave);

    // ResizeObserver for responsive container scaling
    const handleResize = () => {
      const w = Math.max(container.clientWidth, 260);
      const h = Math.max(container.clientHeight, 240);
      const narrow = w < 480;
      camera.fov = narrow ? 38 : 35;
      camera.aspect = w / h;
      camera.position.z = narrow ? 7.0 : w < 640 ? 8.1 : 9.15;
      camera.updateProjectionMatrix();
      renderer.setPixelRatio(getSafePixelRatio());
      renderer.setSize(w, h, false);
    };
    const resizeObserver = new ResizeObserver(handleResize);
    resizeObserver.observe(container);

    // Pause rendering completely when scrolled offscreen or tab hidden
    let inView = true;
    let tabVisible = document.visibilityState === "visible";
    let contextLost = false;
    let rafId = 0;
    let disposed = false;

    const updateTethers = (maxZ: number) => {
      const attr = tetherGeo.getAttribute("position") as THREE.BufferAttribute;
      for (let i = 0; i < corners.length; i += 1) {
        const [cx, cy] = corners[i];
        const idx = i * 6;
        attr.array[idx] = cx;
        attr.array[idx + 1] = cy;
        attr.array[idx + 2] = CARD_DEPTH / 2 + 0.02;
        attr.array[idx + 3] = cx;
        attr.array[idx + 4] = cy;
        attr.array[idx + 5] = maxZ;
      }
      attr.needsUpdate = true;
      tetherMat.opacity = THREE.MathUtils.clamp((maxZ - 0.35) * 0.42, 0.08, 0.45);
    };

    const updateNetwork = (elapsed: number) => {
      const pAttr = particleGeo.getAttribute("position") as THREE.BufferAttribute;
      for (let i = 0; i < nodeCount; i += 1) {
        const ix = i * 3;
        livePositions[ix] = basePositions[ix] + Math.sin(elapsed * 0.42 + i) * velocities[ix] * 2.4;
        livePositions[ix + 1] = basePositions[ix + 1] + Math.cos(elapsed * 0.36 + i * 1.3) * velocities[ix + 1] * 2.4;
        livePositions[ix + 2] = basePositions[ix + 2] + Math.sin(elapsed * 0.28 + i * 0.7) * velocities[ix + 2] * 2.2;
      }
      pAttr.needsUpdate = true;

      const lAttr = netGeo.getAttribute("position") as THREE.BufferAttribute;
      let seg = 0;
      const thresholdSq = isCompact ? 6.2 : 5.6;
      for (let i = 0; i < nodeCount && seg < maxSegments; i += 1) {
        for (let j = i + 1; j < nodeCount && seg < maxSegments; j += 1) {
          const dx = livePositions[i * 3] - livePositions[j * 3];
          const dy = livePositions[i * 3 + 1] - livePositions[j * 3 + 1];
          const dz = livePositions[i * 3 + 2] - livePositions[j * 3 + 2];
          if (dx * dx + dy * dy + dz * dz < thresholdSq) {
            const offset = seg * 6;
            lAttr.array[offset] = livePositions[i * 3];
            lAttr.array[offset + 1] = livePositions[i * 3 + 1];
            lAttr.array[offset + 2] = livePositions[i * 3 + 2];
            lAttr.array[offset + 3] = livePositions[j * 3];
            lAttr.array[offset + 4] = livePositions[j * 3 + 1];
            lAttr.array[offset + 5] = livePositions[j * 3 + 2];
            seg += 1;
          }
        }
      }
      netGeo.setDrawRange(0, seg * 2);
      lAttr.needsUpdate = true;
    };

    const clock = new THREE.Clock();
    const renderFrame = (elapsed: number, animate: boolean) => {
      const target = LAYER_TARGETS[layerModeRef.current];
      const lerpAmt = animate ? 0.085 : 1;

      ocrLayer.group.position.z = THREE.MathUtils.lerp(ocrLayer.group.position.z, target.ocrZ, lerpAmt);
      mrzLayer.group.position.z = THREE.MathUtils.lerp(mrzLayer.group.position.z, target.mrzZ, lerpAmt);
      intLayer.group.position.z = THREE.MathUtils.lerp(intLayer.group.position.z, target.intZ, lerpAmt);

      ocrLayer.mat.opacity = THREE.MathUtils.lerp(ocrLayer.mat.opacity, target.ocrOpacity, lerpAmt);
      mrzLayer.mat.opacity = THREE.MathUtils.lerp(mrzLayer.mat.opacity, target.mrzOpacity, lerpAmt);
      intLayer.mat.opacity = THREE.MathUtils.lerp(intLayer.mat.opacity, target.intOpacity, lerpAmt);

      ocrLayer.frameMat.opacity = Math.min(ocrLayer.mat.opacity * 0.9, 0.85);
      mrzLayer.frameMat.opacity = Math.min(mrzLayer.mat.opacity * 0.9, 0.85);
      intLayer.frameMat.opacity = Math.min(intLayer.mat.opacity * 0.9, 0.85);

      const maxZ = Math.max(ocrLayer.group.position.z, mrzLayer.group.position.z, intLayer.group.position.z);
      updateTethers(maxZ);

      const baseYaw = container.clientWidth < 480 ? -0.18 : -0.26;
      const basePitch = container.clientWidth < 480 ? -0.06 : -0.09;
      const desiredYaw = baseYaw + pointerX * 0.24 + userYaw + (animate ? Math.sin(elapsed * 0.45) * 0.05 : 0);
      const desiredPitch = basePitch + pointerY * 0.13 + userPitch + (animate ? Math.cos(elapsed * 0.35) * 0.03 : 0);
      smoothYaw = THREE.MathUtils.lerp(smoothYaw, desiredYaw, animate ? 0.07 : 1);
      smoothPitch = THREE.MathUtils.lerp(smoothPitch, desiredPitch, animate ? 0.07 : 1);

      cardAssembly.rotation.y = smoothYaw;
      cardAssembly.rotation.x = smoothPitch;
      cardAssembly.rotation.z = animate ? Math.sin(elapsed * 0.5) * 0.018 + 0.025 : 0.025;
      cardAssembly.position.y = animate ? -0.04 + Math.sin(elapsed * 0.85) * 0.08 : -0.04;

      shieldGroup.position.y = animate ? 1.48 + Math.sin(elapsed * 1.15 + 0.8) * 0.1 : 1.48;
      shieldGroup.rotation.y = animate ? Math.sin(elapsed * 0.65) * 0.24 - 0.18 : -0.18;
      shieldCore.rotation.y = animate ? elapsed * 1.2 : 0.4;

      if (animate) {
        sheenUniforms.uTime.value = elapsed;
        const scanNorm = Math.sin(elapsed * 1.15);
        scanPlane.position.y = scanNorm * (CARD_H / 2 - 0.14);
        scanPlane.visible = true;
        outerRing.rotation.z = elapsed * 0.11;
        midRing.rotation.z = -elapsed * 0.085;
        cage.rotation.y = elapsed * 0.04;
        cage.rotation.x = elapsed * 0.022;
        updateNetwork(elapsed);
      } else {
        scanPlane.visible = false;
      }

      if (!dragActive && animate) {
        userYaw = THREE.MathUtils.lerp(userYaw, 0, 0.012);
        userPitch = THREE.MathUtils.lerp(userPitch, 0, 0.012);
      }

      renderer.render(scene, camera);
    };

    // Initial deterministic pose + network frame
    updateNetwork(0);
    renderFrame(0, !reducedMotionRef.current);

    const tick = () => {
      if (disposed || contextLost || !inView || !tabVisible) {
        rafId = 0;
        return;
      }
      const elapsed = clock.getElapsedTime();
      renderFrame(elapsed, !reducedMotionRef.current);
      if (!reducedMotionRef.current) {
        rafId = requestAnimationFrame(tick);
      } else {
        rafId = 0;
      }
    };

    const startLoop = () => {
      if (!rafId && !disposed && !contextLost && inView && tabVisible) {
        if (reducedMotionRef.current) {
          renderFrame(clock.getElapsedTime(), false);
        } else {
          rafId = requestAnimationFrame(tick);
        }
      }
    };

    redrawRef.current = () => {
      if (!disposed && !contextLost && inView && tabVisible) {
        if (reducedMotionRef.current) {
          renderFrame(clock.getElapsedTime(), false);
        } else if (!rafId) {
          startLoop();
        }
      }
    };

    const intersectionObserver = new IntersectionObserver(
      (entries) => {
        inView = entries.some((entry) => entry.isIntersecting);
        if (inView) startLoop();
      },
      { threshold: 0.04 }
    );
    intersectionObserver.observe(container);

    const onVisibilityChange = () => {
      tabVisible = document.visibilityState === "visible";
      if (tabVisible) startLoop();
    };
    document.addEventListener("visibilitychange", onVisibilityChange);

    const onContextLost = (e: Event) => {
      e.preventDefault();
      contextLost = true;
      if (rafId) {
        cancelAnimationFrame(rafId);
        rafId = 0;
      }
      setFallbackReason("lost");
      onWebGLStatusChange?.(false);
    };
    renderer.domElement.addEventListener("webglcontextlost", onContextLost);

    startLoop();

    return () => {
      disposed = true;
      redrawRef.current = null;
      if (rafId) cancelAnimationFrame(rafId);
      intersectionObserver.disconnect();
      resizeObserver.disconnect();
      document.removeEventListener("visibilitychange", onVisibilityChange);
      window.removeEventListener("pointerup", onPointerUp);
      renderer.domElement.removeEventListener("pointermove", onPointerMove);
      renderer.domElement.removeEventListener("pointerdown", onPointerDown);
      renderer.domElement.removeEventListener("pointerleave", onPointerLeave);
      renderer.domElement.removeEventListener("webglcontextlost", onContextLost);
      scene.environment = null;
      envTarget.dispose();
      disposeObject3D(scene);
      renderer.dispose();
      renderer.forceContextLoss();
      if (renderer.domElement.parentNode === container) {
        container.removeChild(renderer.domElement);
      }
    };
  }, [onWebGLStatusChange]);

  if (fallbackReason !== "none") {
    return <SceneFallback reason={fallbackReason} />;
  }

  return (
    <div
      ref={containerRef}
      className="relative w-full h-[270px] sm:h-[390px] lg:h-[500px] select-none touch-pan-y"
      data-testid="aurelion-hero-3d-canvas"
    />
  );
}
