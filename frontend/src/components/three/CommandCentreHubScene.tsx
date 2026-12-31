"use client";

import React, { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import {
  AURELION_PALETTE,
  disposeObject3D,
  getSafePixelRatio,
  isWebGLAvailable,
} from "./webglSupport";
import { createStudioEnvironment, createBackdropGlowTexture } from "./studioEnvironment";
import { usePrefersReducedMotion } from "./usePrefersReducedMotion";
import { SceneFallback } from "./SceneFallback";

export interface CommandStationItem {
  id: string;
  label: string;
  shortLabel: string;
  href: string;
  metric: string;
  colorHex: string;
  colorNum: number;
  description: string;
}

interface CommandCentreHubSceneProps {
  stations: CommandStationItem[];
  selectedId: string;
  onSelect: (id: string) => void;
  totalCases: number;
  pendingCases: number;
}

function makeStationLabelTexture(text: string, colorHex: string): THREE.CanvasTexture {
  const c = document.createElement("canvas");
  c.width = 256;
  c.height = 64;
  const ctx = c.getContext("2d");
  if (ctx) {
    ctx.clearRect(0, 0, 256, 64);
    ctx.fillStyle = "rgba(4, 10, 20, 0.88)";
    ctx.strokeStyle = colorHex;
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.roundRect(6, 10, 244, 44, 10);
    ctx.fill();
    ctx.stroke();
    ctx.fillStyle = "#F5F7FA";
    ctx.font = "700 18px 'JetBrains Mono', monospace";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(text.slice(0, 18), 128, 32);
  }
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.needsUpdate = true;
  return tex;
}

/**
 * Interactive 8-station 3D Cybersecurity Intelligence Command Centre.
 * Supports pointer hover/click selection, drag-to-orbit, wheel zoom, smooth focus lerp,
 * reduced-motion, non-WebGL fallback, and full GPU disposal.
 */
export default function CommandCentreHubScene({
  stations,
  selectedId,
  onSelect,
  totalCases,
  pendingCases,
}: CommandCentreHubSceneProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const selectedRef = useRef(selectedId);
  const onSelectRef = useRef(onSelect);
  const reducedMotion = usePrefersReducedMotion();
  const reducedRef = useRef(reducedMotion);
  const [fallback, setFallback] = useState(false);

  useEffect(() => {
    selectedRef.current = selectedId;
  }, [selectedId]);
  useEffect(() => {
    onSelectRef.current = onSelect;
  }, [onSelect]);
  useEffect(() => {
    reducedRef.current = reducedMotion;
  }, [reducedMotion]);

  useEffect(() => {
    const container = containerRef.current;
    if (!container || stations.length === 0) return;

    if (!isWebGLAvailable()) {
      Promise.resolve().then(() => setFallback(true));
      return;
    }

    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({
        antialias: true,
        alpha: true,
        powerPreference: "low-power",
      });
    } catch {
      Promise.resolve().then(() => setFallback(true));
      return;
    }

    const w = Math.max(container.clientWidth, 320);
    const h = Math.max(container.clientHeight, 300);
    renderer.setPixelRatio(getSafePixelRatio());
    renderer.setSize(w, h, false);
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.24;
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.domElement.style.width = "100%";
    renderer.domElement.style.height = "100%";
    renderer.domElement.style.display = "block";
    renderer.domElement.style.cursor = "grab";
    renderer.domElement.setAttribute("aria-hidden", "true");
    renderer.domElement.setAttribute("role", "presentation");
    container.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    const envTarget = createStudioEnvironment(renderer);
    scene.environment = envTarget.texture;

    const camera = new THREE.PerspectiveCamera(40, w / h, 0.1, 60);
    const baseRadius = w < 520 ? 12.2 : 11.2;
    camera.position.set(0, 4.7, baseRadius);
    camera.lookAt(0, 0.1, 0);

    scene.add(new THREE.HemisphereLight(0xa5f3fc, 0x050c18, 1.05));
    const key = new THREE.DirectionalLight(0xeef6ff, 1.9);
    key.position.set(6, 9, 7);
    scene.add(key);
    const cyanLight = new THREE.PointLight(AURELION_PALETTE.cyanBright, 24, 24, 1.5);
    cyanLight.position.set(-4.5, 3.2, 3.5);
    scene.add(cyanLight);
    const goldLight = new THREE.PointLight(AURELION_PALETTE.gold, 16, 20, 1.6);
    goldLight.position.set(4.5, 2.0, -3.5);
    scene.add(goldLight);

    // Subtle floor glow & radar grid
    const glowTex = createBackdropGlowTexture(
      "rgba(6, 182, 212, 0.22)",
      "rgba(59, 130, 246, 0.1)",
      "rgba(214, 179, 106, 0.12)"
    );
    const floorGlow = new THREE.Mesh(
      new THREE.PlaneGeometry(14, 14),
      new THREE.MeshBasicMaterial({
        map: glowTex,
        transparent: true,
        depthWrite: false,
        blending: THREE.AdditiveBlending,
      })
    );
    floorGlow.rotation.x = -Math.PI / 2;
    floorGlow.position.y = -1.15;
    scene.add(floorGlow);

    const grid = new THREE.GridHelper(16, 16, 0x1e40af, 0x0f2544);
    grid.position.y = -1.12;
    const gridMat = grid.material as THREE.Material;
    gridMat.transparent = true;
    gridMat.opacity = 0.42;
    scene.add(grid);

    // Outer orbital ring deck
    const deckRing = new THREE.Mesh(
      new THREE.TorusGeometry(4.05, 0.025, 10, 96),
      new THREE.MeshBasicMaterial({ color: AURELION_PALETTE.cyan, transparent: true, opacity: 0.45 })
    );
    deckRing.rotation.x = Math.PI / 2;
    deckRing.position.y = -0.35;
    scene.add(deckRing);

    const innerRing = new THREE.Mesh(
      new THREE.TorusGeometry(2.1, 0.02, 10, 64),
      new THREE.MeshBasicMaterial({ color: AURELION_PALETTE.gold, transparent: true, opacity: 0.42 })
    );
    innerRing.rotation.x = Math.PI / 2;
    innerRing.position.y = -0.15;
    scene.add(innerRing);

    // Central core crystal — reflects live backend presence
    const hubGroup = new THREE.Group();
    scene.add(hubGroup);

    const coreGeo = new THREE.OctahedronGeometry(0.95, 0);
    const coreMat = new THREE.MeshPhysicalMaterial({
      color: pendingCases > 0 ? AURELION_PALETTE.gold : AURELION_PALETTE.cyanBright,
      emissive: totalCases > 0 ? AURELION_PALETTE.cyan : AURELION_PALETTE.electric,
      emissiveIntensity: totalCases > 0 ? 0.55 : 0.25,
      metalness: 0.45,
      roughness: 0.18,
      transparent: true,
      opacity: 0.88,
      envMapIntensity: 1.4,
    });
    const coreMesh = new THREE.Mesh(coreGeo, coreMat);
    coreMesh.position.y = 0.35;
    hubGroup.add(coreMesh);

    const tmpIco = new THREE.IcosahedronGeometry(1.38, 1);
    const coreCage = new THREE.LineSegments(
      new THREE.EdgesGeometry(tmpIco),
      new THREE.LineBasicMaterial({ color: AURELION_PALETTE.goldSoft, transparent: true, opacity: 0.36 })
    );
    tmpIco.dispose();
    coreCage.position.y = 0.35;
    hubGroup.add(coreCage);

    // 8 Interactive Stations
    const pickables: THREE.Object3D[] = [];
    const stationNodes: Array<{
      id: string;
      group: THREE.Group;
      mesh: THREE.Mesh;
      ring: THREE.Mesh;
      baseAngle: number;
      basePos: THREE.Vector3;
      colorNum: number;
    }> = [];

    const radius = 4.05;
    stations.forEach((st, idx) => {
      const angle = (idx / stations.length) * Math.PI * 2 - Math.PI / 2;
      const sx = Math.cos(angle) * radius;
      const sz = Math.sin(angle) * radius;

      const sGroup = new THREE.Group();
      sGroup.position.set(sx, 0, sz);
      hubGroup.add(sGroup);

      // Distinct crisp geometry per station role
      let geo: THREE.BufferGeometry;
      switch (idx % 4) {
        case 0:
          geo = new THREE.OctahedronGeometry(0.42, 0);
          break;
        case 1:
          geo = new THREE.BoxGeometry(0.62, 0.62, 0.62);
          break;
        case 2:
          geo = new THREE.DodecahedronGeometry(0.4, 0);
          break;
        default:
          geo = new THREE.CylinderGeometry(0.32, 0.42, 0.62, 6);
      }
      const mat = new THREE.MeshPhysicalMaterial({
        color: st.colorNum,
        emissive: st.colorNum,
        emissiveIntensity: 0.32,
        metalness: 0.55,
        roughness: 0.22,
        clearcoat: 0.7,
        envMapIntensity: 1.3,
      });
      const mesh = new THREE.Mesh(geo, mat);
      mesh.position.y = 0.28;
      mesh.userData = { stationId: st.id };
      sGroup.add(mesh);
      pickables.push(mesh);

      const pedestal = new THREE.Mesh(
        new THREE.CylinderGeometry(0.5, 0.58, 0.14, 16),
        new THREE.MeshStandardMaterial({ color: 0x0c1828, metalness: 0.65, roughness: 0.35 })
      );
      pedestal.position.y = -0.35;
      sGroup.add(pedestal);

      const haloRing = new THREE.Mesh(
        new THREE.TorusGeometry(0.66, 0.028, 8, 48),
        new THREE.MeshBasicMaterial({ color: st.colorNum, transparent: true, opacity: 0.4 })
      );
      haloRing.rotation.x = Math.PI / 2;
      haloRing.position.y = -0.26;
      sGroup.add(haloRing);

      // Filament link to central core
      const lineGeo = new THREE.BufferGeometry().setFromPoints([
        new THREE.Vector3(0, 0.2, 0),
        new THREE.Vector3(sx, 0.1, sz),
      ]);
      hubGroup.add(
        new THREE.Line(
          lineGeo,
          new THREE.LineBasicMaterial({ color: st.colorNum, transparent: true, opacity: 0.28 })
        )
      );

      // Crisp floating label sprite
      const labelTex = makeStationLabelTexture(st.shortLabel, st.colorHex);
      const sprite = new THREE.Sprite(
        new THREE.SpriteMaterial({ map: labelTex, transparent: true, depthWrite: false })
      );
      sprite.scale.set(2.05, 0.52, 1);
      sprite.position.set(0, 1.15, 0);
      sprite.userData = { stationId: st.id };
      sGroup.add(sprite);
      pickables.push(sprite);

      stationNodes.push({
        id: st.id,
        group: sGroup,
        mesh,
        ring: haloRing,
        baseAngle: angle,
        basePos: new THREE.Vector3(sx, 0, sz),
        colorNum: st.colorNum,
      });
    });

    // Camera orbit & interaction state
    let yaw = 0.25;
    let pitch = 0.47;
    let zoom = baseRadius;
    let hoveredId: string | null = null;
    let dragging = false;
    let movedDist = 0;
    let lastX = 0;
    let lastY = 0;
    const raycaster = new THREE.Raycaster();
    const ndc = new THREE.Vector2();

    const hitStation = (clientX: number, clientY: number): string | null => {
      const rect = renderer.domElement.getBoundingClientRect();
      ndc.x = ((clientX - rect.left) / rect.width) * 2 - 1;
      ndc.y = -((clientY - rect.top) / rect.height) * 2 + 1;
      raycaster.setFromCamera(ndc, camera);
      const hits = raycaster.intersectObjects(pickables, false);
      return hits.length > 0 ? (hits[0].object.userData?.stationId as string) || null : null;
    };

    const onDown = (e: PointerEvent) => {
      dragging = true;
      movedDist = 0;
      lastX = e.clientX;
      lastY = e.clientY;
      renderer.domElement.style.cursor = "grabbing";
    };
    const onMove = (e: PointerEvent) => {
      if (dragging) {
        const dx = e.clientX - lastX;
        const dy = e.clientY - lastY;
        movedDist += Math.hypot(dx, dy);
        yaw -= dx * 0.0065;
        pitch = THREE.MathUtils.clamp(pitch + dy * 0.0045, 0.2, 1.05);
        lastX = e.clientX;
        lastY = e.clientY;
      } else {
        const hId = hitStation(e.clientX, e.clientY);
        hoveredId = hId;
        renderer.domElement.style.cursor = hId ? "pointer" : "grab";
      }
    };
    const onUp = (e: PointerEvent) => {
      if (dragging && movedDist < 6) {
        const clicked = hitStation(e.clientX, e.clientY);
        if (clicked) onSelectRef.current(clicked);
      }
      dragging = false;
      renderer.domElement.style.cursor = hoveredId ? "pointer" : "grab";
    };
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      zoom = THREE.MathUtils.clamp(zoom + e.deltaY * 0.005, 6.8, 15.0);
    };

    renderer.domElement.addEventListener("pointerdown", onDown);
    window.addEventListener("pointermove", onMove, { passive: true });
    window.addEventListener("pointerup", onUp);
    renderer.domElement.addEventListener("wheel", onWheel, { passive: false });

    const onResize = () => {
      const nw = Math.max(container.clientWidth, 300);
      const nh = Math.max(container.clientHeight, 260);
      camera.aspect = nw / nh;
      camera.updateProjectionMatrix();
      renderer.setPixelRatio(getSafePixelRatio());
      renderer.setSize(nw, nh, false);
    };
    const ro = new ResizeObserver(onResize);
    ro.observe(container);

    let inView = true;
    let tabVisible = document.visibilityState === "visible";
    let contextLost = false;
    let disposed = false;
    let rafId = 0;
    const clock = new THREE.Clock();

    const renderFrame = (t: number, animate: boolean) => {
      if (animate && !dragging) {
        yaw += 0.0014;
      }
      const cx = Math.sin(yaw) * Math.cos(pitch) * zoom;
      const cy = Math.sin(pitch) * zoom + 0.35;
      const cz = Math.cos(yaw) * Math.cos(pitch) * zoom;
      camera.position.lerp(new THREE.Vector3(cx, cy, cz), animate ? 0.14 : 1);
      camera.lookAt(0, 0.18, 0);

      if (animate) {
        coreMesh.rotation.y = t * 0.45;
        coreMesh.rotation.x = Math.sin(t * 0.35) * 0.18;
        coreCage.rotation.y = -t * 0.22;
      }

      const activeId = selectedRef.current;
      stationNodes.forEach((n, idx) => {
        const isSel = n.id === activeId;
        const isHov = n.id === hoveredId;
        const targetY = isSel ? 0.22 : isHov ? 0.12 : 0;
        const bob = animate ? Math.sin(t * 1.4 + idx * 0.9) * 0.06 : 0;
        n.group.position.y = THREE.MathUtils.lerp(n.group.position.y, targetY + bob, animate ? 0.12 : 1);
        const sTarget = isSel ? 1.24 : isHov ? 1.12 : 1.0;
        const curS = n.mesh.scale.x;
        const nextS = THREE.MathUtils.lerp(curS, sTarget, animate ? 0.12 : 1);
        n.mesh.scale.setScalar(nextS);
        if (animate) {
          n.mesh.rotation.y = t * (isSel ? 0.9 : 0.35) + idx;
        }
        const m = n.mesh.material as THREE.MeshPhysicalMaterial;
        m.emissiveIntensity = isSel ? 0.95 : isHov ? 0.65 : 0.28;
        const rm = n.ring.material as THREE.MeshBasicMaterial;
        rm.opacity = isSel ? 0.95 : isHov ? 0.72 : 0.34;
        n.ring.scale.setScalar(isSel ? 1.22 : 1.0);
      });

      renderer.render(scene, camera);
    };

    renderFrame(0, !reducedRef.current);

    const tick = () => {
      if (disposed || contextLost || !inView || !tabVisible || reducedRef.current) {
        rafId = 0;
        return;
      }
      renderFrame(clock.getElapsedTime(), true);
      rafId = requestAnimationFrame(tick);
    };
    const start = () => {
      if (!rafId && !disposed && !contextLost && inView && tabVisible && !reducedRef.current) {
        rafId = requestAnimationFrame(tick);
      }
    };

    const io = new IntersectionObserver(
      (entries) => {
        inView = entries.some((en) => en.isIntersecting);
        if (inView) start();
      },
      { threshold: 0.02 }
    );
    io.observe(container);

    const onVis = () => {
      tabVisible = document.visibilityState === "visible";
      if (tabVisible) start();
    };
    document.addEventListener("visibilitychange", onVis);

    const onLost = (e: Event) => {
      e.preventDefault();
      contextLost = true;
      if (rafId) cancelAnimationFrame(rafId);
      setFallback(true);
    };
    renderer.domElement.addEventListener("webglcontextlost", onLost);

    start();

    return () => {
      disposed = true;
      if (rafId) cancelAnimationFrame(rafId);
      io.disconnect();
      ro.disconnect();
      document.removeEventListener("visibilitychange", onVis);
      renderer.domElement.removeEventListener("pointerdown", onDown);
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
      renderer.domElement.removeEventListener("wheel", onWheel);
      renderer.domElement.removeEventListener("webglcontextlost", onLost);
      scene.environment = null;
      envTarget.dispose();
      disposeObject3D(scene);
      renderer.dispose();
      renderer.forceContextLoss();
      if (renderer.domElement.parentNode === container) {
        container.removeChild(renderer.domElement);
      }
    };
  }, [stations, totalCases, pendingCases]);

  if (fallback) {
    return <SceneFallback compact reason="unavailable" />;
  }

  return (
    <div
      ref={containerRef}
      data-testid="command-centre-hub-3d"
      className="relative w-full h-[320px] sm:h-[390px] lg:h-[420px] rounded-xl overflow-hidden bg-[#040812]/90 border border-[#1B2D45]"
    />
  );
}
