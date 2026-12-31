"use client";

import React, { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import {
  AURELION_PALETTE,
  disposeObject3D,
  getSafePixelRatio,
  isWebGLAvailable,
} from "./webglSupport";
import { createBackdropGlowTexture, createStudioEnvironment } from "./studioEnvironment";
import { usePrefersReducedMotion } from "./usePrefersReducedMotion";

export interface CommandCenterMetric {
  key: string;
  label: string;
  count: number;
  colorHex: string;
  colorNum: number;
}

interface CommandCenterSceneProps {
  metrics: CommandCenterMetric[];
  totalCases: number | null;
  hasData: boolean;
}

/**
 * 3D Security Activity Rings rendering exclusively real backend case counts.
 * Shows a dormant standby geometry when no cases exist or telemetry is unavailable.
 */
export default function CommandCenterScene({
  metrics,
  totalCases,
  hasData,
}: CommandCenterSceneProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [fallback, setFallback] = useState(false);
  const reducedMotion = usePrefersReducedMotion();
  const reducedRef = useRef(reducedMotion);

  useEffect(() => {
    reducedRef.current = reducedMotion;
  }, [reducedMotion]);

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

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

    const w = Math.max(container.clientWidth, 240);
    const h = Math.max(container.clientHeight, 220);
    renderer.setPixelRatio(getSafePixelRatio());
    renderer.setSize(w, h, false);
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.24;
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.domElement.style.width = "100%";
    renderer.domElement.style.height = "100%";
    renderer.domElement.style.display = "block";
    renderer.domElement.setAttribute("aria-hidden", "true");
    renderer.domElement.setAttribute("role", "presentation");
    container.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    const envTarget = createStudioEnvironment(renderer);
    scene.environment = envTarget.texture;

    const camera = new THREE.PerspectiveCamera(38, w / h, 0.1, 40);
    camera.position.set(0, 1.35, 6.4);
    camera.lookAt(0, 0, 0);

    scene.add(new THREE.HemisphereLight(0xa5f3fc, 0x0b1629, 1.15));
    const dir = new THREE.DirectionalLight(0xeef6ff, 1.8);
    dir.position.set(4, 6, 5);
    scene.add(dir);
    const cyan = new THREE.PointLight(AURELION_PALETTE.cyanBright, 16, 14, 1.6);
    cyan.position.set(-3, 2, 2);
    scene.add(cyan);

    const glowTex = createBackdropGlowTexture(
      "rgba(6, 182, 212, 0.24)",
      "rgba(59, 130, 246, 0.12)",
      "rgba(214, 179, 106, 0.12)"
    );
    const halo = new THREE.Mesh(
      new THREE.PlaneGeometry(7.2, 5.8),
      new THREE.MeshBasicMaterial({
        map: glowTex,
        transparent: true,
        depthWrite: false,
        blending: THREE.AdditiveBlending,
      })
    );
    halo.position.z = -2.0;
    scene.add(halo);

    const root = new THREE.Group();
    root.rotation.x = 0.42;
    scene.add(root);

    // Central crystalline command core
    const core = new THREE.Mesh(
      new THREE.OctahedronGeometry(0.54, 0),
      new THREE.MeshPhysicalMaterial({
        color: hasData ? AURELION_PALETTE.cyan : 0x334155,
        emissive: hasData ? AURELION_PALETTE.cyan : 0x0f172a,
        emissiveIntensity: hasData ? 0.35 : 0.1,
        metalness: 0.72,
        roughness: 0.18,
        clearcoat: 1,
        envMapIntensity: 1.4,
      })
    );
    root.add(core);

    const tmpIco = new THREE.IcosahedronGeometry(0.76, 0);
    const coreWire = new THREE.LineSegments(
      new THREE.EdgesGeometry(tmpIco),
      new THREE.LineBasicMaterial({
        color: AURELION_PALETTE.goldSoft,
        transparent: true,
        opacity: hasData ? 0.58 : 0.24,
      })
    );
    tmpIco.dispose();
    root.add(coreWire);

    const denom =
      typeof totalCases === "number" && totalCases > 0
        ? totalCases
        : metrics.reduce((acc, m) => acc + Math.max(0, m.count), 0);

    const rings: THREE.Object3D[] = [];
    const baseRadius = 1.18;
    const step = 0.28;

    const visibleMetrics = hasData && denom > 0 ? metrics.filter((m) => m.count > 0).slice(0, 5) : [];

    if (visibleMetrics.length === 0) {
      // Dormant reference track only (never fake proportions)
      const track = new THREE.Mesh(
        new THREE.TorusGeometry(1.55, 0.025, 10, 80),
        new THREE.MeshBasicMaterial({ color: 0x334155, transparent: true, opacity: 0.55 })
      );
      root.add(track);
      rings.push(track);
    } else {
      visibleMetrics.forEach((m, idx) => {
        const radius = baseRadius + idx * step;
        const frac = THREE.MathUtils.clamp(m.count / denom, 0.04, 1);
        const arc = frac * Math.PI * 2;

        // Subtle base guide track
        const guide = new THREE.Mesh(
          new THREE.TorusGeometry(radius, 0.012, 8, 72),
          new THREE.MeshBasicMaterial({ color: 0x1e324a, transparent: true, opacity: 0.45 })
        );
        root.add(guide);

        // Actual proportional data arc
        const seg = new THREE.Mesh(
          new THREE.TorusGeometry(radius, 0.055, 14, Math.max(16, Math.round(frac * 72)), arc),
          new THREE.MeshPhysicalMaterial({
            color: m.colorNum,
            emissive: m.colorNum,
            emissiveIntensity: 0.34,
            metalness: 0.55,
            roughness: 0.22,
            clearcoat: 0.7,
            envMapIntensity: 1.3,
          })
        );
        seg.rotation.z = idx * 0.9;
        seg.position.z = (idx - visibleMetrics.length / 2) * 0.08;
        root.add(seg);
        rings.push(seg);
      });
    }

    const onResize = () => {
      const nw = Math.max(container.clientWidth, 220);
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
    const clock = new THREE.Clock();

    const render = (t: number, animate: boolean) => {
      if (animate) {
        core.rotation.y = t * 0.55;
        core.rotation.x = t * 0.28;
        coreWire.rotation.y = -t * 0.3;
        rings.forEach((r, i) => {
          r.rotation.z = i * 0.9 + t * (i % 2 === 0 ? 0.14 : -0.1);
        });
        root.rotation.y = Math.sin(t * 0.4) * 0.22;
      }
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
      if (!rafId && !disposed && !contextLost && inView && tabVisible && !reducedRef.current) {
        rafId = requestAnimationFrame(tick);
      }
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
      if (rafId) cancelAnimationFrame(rafId);
      io.disconnect();
      ro.disconnect();
      document.removeEventListener("visibilitychange", onVis);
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
  }, [metrics, totalCases, hasData]);

  if (fallback) {
    return (
      <div
        className="w-full h-[220px] rounded-xl bg-[#070D19] border border-[#1B2D45] flex flex-col items-center justify-center p-4 text-center gap-2"
        data-testid="command-center-3d-fallback"
      >
        <div className="text-[11px] font-mono uppercase tracking-[0.16em] text-[#22D3EE]">
          Activity Rings (2D Fallback)
        </div>
        <div className="text-xs text-[#9AA9BA]">
          {hasData && totalCases ? `${totalCases} total case(s) loaded from backend.` : "No live screening data available."}
        </div>
      </div>
    );
  }

  return (
    <div
      ref={containerRef}
      className="relative w-full h-[220px] sm:h-[240px] rounded-xl overflow-hidden bg-[#050B16]/75 border border-[#1B2D45]"
      data-testid="command-center-3d-canvas"
    />
  );
}
