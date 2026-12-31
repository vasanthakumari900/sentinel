"use client";

import React, { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import {
  AURELION_PALETTE,
  disposeObject3D,
  getSafePixelRatio,
  isWebGLAvailable,
} from "./webglSupport";
import { createStudioEnvironment } from "./studioEnvironment";
import { usePrefersReducedMotion } from "./usePrefersReducedMotion";
import type { LedgerRecordItem } from "@/lib/types";

interface AuditLedgerChainSceneProps {
  records: LedgerRecordItem[];
  selectedIndex: number;
  onSelectIndex: (index: number) => void;
}

function colorForStatus(status: string): number {
  const s = (status || "").toUpperCase();
  if (s.includes("VALID") || s.includes("MATCH") || s.includes("OK")) {
    return AURELION_PALETTE.success;
  }
  if (s.includes("FAIL") || s.includes("TAMPER") || s.includes("MISMATCH") || s.includes("BROKEN")) {
    return AURELION_PALETTE.danger;
  }
  return AURELION_PALETTE.gold;
}

function createBlockLabelTexture(entryNum: string, caseRef: string, hex: string, maxAniso: number) {
  const c = document.createElement("canvas");
  c.width = 256;
  c.height = 256;
  const ctx = c.getContext("2d");
  if (ctx) {
    ctx.fillStyle = "#081220";
    ctx.fillRect(0, 0, 256, 256);
    ctx.strokeStyle = hex;
    ctx.lineWidth = 6;
    ctx.strokeRect(10, 10, 236, 236);
    ctx.fillStyle = hex;
    ctx.font = "700 42px 'JetBrains Mono', monospace";
    ctx.textAlign = "center";
    ctx.fillText(entryNum, 128, 118);
    ctx.fillStyle = "#E2E8F0";
    ctx.font = "500 18px 'JetBrains Mono', monospace";
    ctx.fillText(caseRef.slice(0, 16), 128, 164);
  }
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = Math.min(maxAniso, 4);
  tex.needsUpdate = true;
  return tex;
}

/**
 * Interactive 3D visualization strictly of real backend internal hash-chain ledger entries.
 * Renders an empty placeholder notice when zero real records exist (never decorative fake blocks).
 */
export default function AuditLedgerChainScene({
  records,
  selectedIndex,
  onSelectIndex,
}: AuditLedgerChainSceneProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const selectedRef = useRef(selectedIndex);
  const onSelectRef = useRef(onSelectIndex);
  const redrawRef = useRef<(() => void) | null>(null);
  const reducedMotion = usePrefersReducedMotion();
  const reducedRef = useRef(reducedMotion);
  const [fallback, setFallback] = useState(false);

  useEffect(() => {
    selectedRef.current = selectedIndex;
    redrawRef.current?.();
  }, [selectedIndex]);

  useEffect(() => {
    onSelectRef.current = onSelectIndex;
  }, [onSelectIndex]);

  useEffect(() => {
    reducedRef.current = reducedMotion;
    redrawRef.current?.();
  }, [reducedMotion]);

  useEffect(() => {
    const container = containerRef.current;
    if (!container || records.length === 0) return;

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

    const w = Math.max(container.clientWidth, 280);
    const h = Math.max(container.clientHeight, 220);
    renderer.setPixelRatio(getSafePixelRatio());
    renderer.setSize(w, h, false);
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.22;
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.domElement.style.width = "100%";
    renderer.domElement.style.height = "100%";
    renderer.domElement.style.display = "block";
    renderer.domElement.setAttribute("aria-hidden", "true");
    renderer.domElement.setAttribute("role", "presentation");
    container.appendChild(renderer.domElement);

    const maxAniso = renderer.capabilities.getMaxAnisotropy();
    const scene = new THREE.Scene();
    scene.fog = new THREE.FogExp2(0x050b16, 0.04);
    const envTarget = createStudioEnvironment(renderer);
    scene.environment = envTarget.texture;

    const camera = new THREE.PerspectiveCamera(40, w / h, 0.1, 60);
    scene.add(new THREE.HemisphereLight(0xa5f3fc, 0x0b1629, 1.15));
    const key = new THREE.DirectionalLight(0xeef6ff, 1.8);
    key.position.set(5, 6, 7);
    scene.add(key);

    const grid = new THREE.GridHelper(40, 40, 0x22466e, 0x0e1d33);
    grid.position.y = -1.35;
    (grid.material as THREE.Material).transparent = true;
    (grid.material as THREE.Material).opacity = 0.45;
    scene.add(grid);

    const spacing = 2.1;
    const cubeGeo = new THREE.BoxGeometry(1.15, 1.15, 1.15);
    const edgeGeo = new THREE.EdgesGeometry(cubeGeo);
    const blocks: THREE.Group[] = [];
    const blockEdgeMats: THREE.LineBasicMaterial[] = [];
    const hitTargets: THREE.Mesh[] = [];
    const xs: number[] = [];

    records.forEach((rec, i) => {
      const x = i * spacing;
      xs.push(x);
      const color = colorForStatus(rec.integrity_status);
      const hex = `#${color.toString(16).padStart(6, "0")}`;
      const label = `#${rec.block_index ?? rec.block_number ?? i}`;
      const tex = createBlockLabelTexture(label, rec.case_reference || "RECORD", hex, maxAniso);

      const g = new THREE.Group();
      g.position.set(x, 0, 0);

      const mat = new THREE.MeshPhysicalMaterial({
        map: tex,
        color: 0xffffff,
        metalness: 0.35,
        roughness: 0.25,
        clearcoat: 0.7,
        emissive: color,
        emissiveIntensity: 0.14,
        envMapIntensity: 1.2,
      });
      const cube = new THREE.Mesh(cubeGeo, mat);
      cube.userData = { recordIndex: i };
      g.add(cube);
      hitTargets.push(cube);

      const edgeMat = new THREE.LineBasicMaterial({ color, transparent: true, opacity: 0.55 });
      blockEdgeMats.push(edgeMat);
      g.add(new THREE.LineSegments(edgeGeo, edgeMat));

      scene.add(g);
      blocks.push(g);

      // Connecting cryptographic spine link to previous real block
      if (i > 0) {
        const linkGeo = new THREE.CylinderGeometry(0.055, 0.055, spacing - 1.15, 8);
        linkGeo.rotateZ(Math.PI / 2);
        const link = new THREE.Mesh(
          linkGeo,
          new THREE.MeshBasicMaterial({ color: AURELION_PALETTE.cyanBright, transparent: true, opacity: 0.65 })
        );
        link.position.set(x - spacing / 2, 0, 0);
        scene.add(link);
      }
    });

    const raycaster = new THREE.Raycaster();
    const ptr = new THREE.Vector2();
    const getHit = (e: PointerEvent): number | null => {
      const rect = renderer.domElement.getBoundingClientRect();
      if (!rect.width || !rect.height) return null;
      ptr.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
      ptr.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
      raycaster.setFromCamera(ptr, camera);
      const hits = raycaster.intersectObjects(hitTargets, false);
      if (hits.length > 0 && typeof hits[0].object.userData.recordIndex === "number") {
        return hits[0].object.userData.recordIndex as number;
      }
      return null;
    };

    const onDown = (e: PointerEvent) => {
      const hit = getHit(e);
      if (hit !== null) onSelectRef.current(hit);
    };
    const onMove = (e: PointerEvent) => {
      renderer.domElement.style.cursor = getHit(e) !== null ? "pointer" : "default";
    };
    renderer.domElement.addEventListener("pointerdown", onDown);
    renderer.domElement.addEventListener("pointermove", onMove);

    const onResize = () => {
      const nw = Math.max(container.clientWidth, 260);
      const nh = Math.max(container.clientHeight, 200);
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
    let camX = xs[THREE.MathUtils.clamp(selectedRef.current, 0, xs.length - 1)] || 0;
    const clock = new THREE.Clock();

    const render = (t: number, animate: boolean) => {
      const idx = THREE.MathUtils.clamp(selectedRef.current, 0, xs.length - 1);
      const tx = xs[idx];
      const k = animate ? 0.1 : 1;
      camX = THREE.MathUtils.lerp(camX, tx, k);
      camera.position.set(camX, 1.4, w < 520 ? 5.6 : 6.4);
      camera.lookAt(camX, 0.05, 0);

      blocks.forEach((b, i) => {
        const active = i === idx;
        b.position.y = THREE.MathUtils.lerp(
          b.position.y,
          (active ? 0.35 : 0) + (animate ? Math.sin(t * 1.1 + i * 0.7) * 0.05 : 0),
          k
        );
        const targetScale = active ? 1.18 : 0.92;
        b.scale.setScalar(THREE.MathUtils.lerp(b.scale.x, targetScale, k));
        b.rotation.y = animate ? Math.sin(t * 0.4 + i) * (active ? 0.25 : 0.08) : 0;
        blockEdgeMats[i].opacity = active ? 0.98 : 0.42;
      });
      renderer.render(scene, camera);
    };

    render(0, !reducedRef.current);

    const tick = () => {
      if (disposed || contextLost || !inView || !tabVisible || reducedRef.current) {
        rafId = 0;
        return;
      }
      render(clock.getElapsedTime(), true);
      rafId = requestAnimationFrame(tick);
    };

    const start = () => {
      if (!rafId && !disposed && !contextLost && inView && tabVisible) {
        if (reducedRef.current) render(0, false);
        else rafId = requestAnimationFrame(tick);
      }
    };
    redrawRef.current = () => {
      if (reducedRef.current) render(0, false);
      else start();
    };

    const io = new IntersectionObserver(
      (entries) => {
        inView = entries.some((e) => e.isIntersecting);
        if (inView) start();
      },
      { threshold: 0.05 }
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
      redrawRef.current = null;
      if (rafId) cancelAnimationFrame(rafId);
      io.disconnect();
      ro.disconnect();
      document.removeEventListener("visibilitychange", onVis);
      renderer.domElement.removeEventListener("pointerdown", onDown);
      renderer.domElement.removeEventListener("pointermove", onMove);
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
  }, [records]);

  if (records.length === 0) return null;

  if (fallback) {
    return (
      <div
        className="p-4 rounded-xl bg-[#070D19] border border-[#1B2D45] text-xs font-mono text-[#9AA9BA]"
        data-testid="ledger-3d-fallback"
      >
        3D hash-chain view inactive (WebGL unavailable). Use the ledger records table below.
      </div>
    );
  }

  return (
    <div
      ref={containerRef}
      className="w-full h-[220px] sm:h-[260px] rounded-xl overflow-hidden border border-[#1B2D45] bg-[#050B16]/85"
      data-testid="ledger-3d-canvas"
    />
  );
}
