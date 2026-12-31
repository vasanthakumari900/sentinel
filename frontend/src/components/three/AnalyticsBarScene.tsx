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

export interface AnalyticsBarDatum {
  key: string;
  label: string;
  count: number;
  colorNum: number;
  colorHex: string;
}

interface AnalyticsBarSceneProps {
  data: AnalyticsBarDatum[];
}

/**
 * Data-accurate 3D isometric column chart driven exclusively by real backend counts.
 * Renders null when zero records exist (no fabricated fallback bars).
 */
export default function AnalyticsBarScene({ data }: AnalyticsBarSceneProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [fallback, setFallback] = useState(false);
  const reducedMotion = usePrefersReducedMotion();
  const reducedRef = useRef(reducedMotion);

  const total = data.reduce((a, d) => a + Math.max(0, d.count), 0);

  useEffect(() => {
    reducedRef.current = reducedMotion;
  }, [reducedMotion]);

  useEffect(() => {
    const container = containerRef.current;
    if (!container || total <= 0) return;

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

    const w = Math.max(container.clientWidth, 260);
    const h = Math.max(container.clientHeight, 220);
    renderer.setPixelRatio(getSafePixelRatio());
    renderer.setSize(w, h, false);
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.2;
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

    const camera = new THREE.PerspectiveCamera(36, w / h, 0.1, 40);
    camera.position.set(0, 3.1, 7.6);
    camera.lookAt(0, 0.75, 0);

    scene.add(new THREE.HemisphereLight(0xa5f3fc, 0x0b1629, 1.15));
    const key = new THREE.DirectionalLight(0xeef6ff, 1.9);
    key.position.set(5, 7, 6);
    scene.add(key);

    const grid = new THREE.GridHelper(12, 12, 0x22466e, 0x0e1d33);
    grid.position.y = 0;
    (grid.material as THREE.Material).transparent = true;
    (grid.material as THREE.Material).opacity = 0.55;
    scene.add(grid);

    const maxVal = Math.max(1, ...data.map((d) => d.count));
    const group = new THREE.Group();
    scene.add(group);

    const spacing = Math.min(1.45, 7.0 / Math.max(1, data.length));
    const startX = -((data.length - 1) * spacing) / 2;

    data.forEach((d, idx) => {
      const hVal = Math.max(0.08, (d.count / maxVal) * 2.5);
      const geo = new THREE.BoxGeometry(0.68, hVal, 0.68);
      const mat = new THREE.MeshPhysicalMaterial({
        color: d.colorNum,
        emissive: d.colorNum,
        emissiveIntensity: 0.24,
        metalness: 0.55,
        roughness: 0.24,
        clearcoat: 0.7,
        envMapIntensity: 1.3,
      });
      const mesh = new THREE.Mesh(geo, mat);
      mesh.position.set(startX + idx * spacing, hVal / 2, 0);
      group.add(mesh);

      const edges = new THREE.LineSegments(
        new THREE.EdgesGeometry(geo),
        new THREE.LineBasicMaterial({ color: AURELION_PALETTE.goldSoft, transparent: true, opacity: 0.45 })
      );
      edges.position.copy(mesh.position);
      group.add(edges);
    });

    const onResize = () => {
      const nw = Math.max(container.clientWidth, 240);
      const nh = Math.max(container.clientHeight, 200);
      camera.aspect = nw / nh;
      camera.updateProjectionMatrix();
      renderer.setPixelRatio(getSafePixelRatio());
      renderer.setSize(nw, nh, false);
      renderer.render(scene, camera);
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
      group.rotation.y = animate ? Math.sin(t * 0.35) * 0.22 : -0.18;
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
  }, [data, total]);

  if (total <= 0) return null;

  if (fallback) {
    return (
      <div className="p-4 rounded-xl bg-[#070D19] border border-[#1B2D45] text-xs font-mono text-[#9AA9BA]">
        3D distribution view inactive (WebGL unavailable). See 2D bars below.
      </div>
    );
  }

  return (
    <div
      ref={containerRef}
      className="w-full h-[210px] sm:h-[235px] rounded-xl overflow-hidden border border-[#1B2D45] bg-[#050B16]/85"
      data-testid="analytics-3d-canvas"
    />
  );
}
