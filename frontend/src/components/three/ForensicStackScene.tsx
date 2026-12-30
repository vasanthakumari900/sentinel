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

export interface ForensicRegionItem {
  x: number;
  y: number;
  w: number;
  h: number;
  reason?: string;
}

interface ForensicStackSceneProps {
  originalSrc: string;
  processedSrc?: string;
  heatmapSrc?: string;
  suspiciousRegions?: ForensicRegionItem[];
  showOriginal: boolean;
  showProcessed: boolean;
  showHeatmap: boolean;
  showRegions: boolean;
  exploded: boolean;
}

function loadBlobTexture(url: string, maxAnisotropy: number): Promise<THREE.Texture> {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.crossOrigin = "anonymous";
    img.onload = () => {
      const tex = new THREE.Texture(img);
      tex.colorSpace = THREE.SRGBColorSpace;
      tex.anisotropy = Math.min(maxAnisotropy, 8);
      tex.needsUpdate = true;
      resolve(tex);
    };
    img.onerror = () => reject(new Error("Failed to decode document blob texture"));
    img.src = url;
  });
}

function createRoiOverlayTexture(
  regions: ForensicRegionItem[],
  naturalW: number,
  naturalH: number
): THREE.CanvasTexture {
  const W = 1024;
  const H = Math.max(256, Math.round((naturalH / Math.max(naturalW, 1)) * W));
  const canvas = document.createElement("canvas");
  canvas.width = W;
  canvas.height = H;
  const ctx = canvas.getContext("2d");
  if (ctx) {
    ctx.clearRect(0, 0, W, H);
    ctx.strokeStyle = "#22D3EE";
    ctx.lineWidth = 4;
    for (const r of regions) {
      const x = (r.x / Math.max(naturalW, 1)) * W;
      const y = (r.y / Math.max(naturalH, 1)) * H;
      const w = (r.w / Math.max(naturalW, 1)) * W;
      const h = (r.h / Math.max(naturalH, 1)) * H;
      ctx.fillStyle = "rgba(34, 211, 238, 0.14)";
      ctx.fillRect(x, y, w, h);
      ctx.strokeRect(x, y, w, h);
      if (r.reason) {
        ctx.fillStyle = "rgba(4, 8, 18, 0.9)";
        const label = r.reason.slice(0, 28);
        ctx.fillRect(x, Math.max(0, y - 28), label.length * 10 + 16, 24);
        ctx.fillStyle = "#22D3EE";
        ctx.font = "600 14px 'JetBrains Mono', monospace";
        ctx.fillText(label, x + 8, Math.max(17, y - 10));
      }
    }
  }
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.needsUpdate = true;
  return tex;
}

/**
 * Interactive exploded 3D layer stack built exclusively from real authenticated document blobs.
 * Never fabricates heatmaps, processed previews, or suspicious region boxes.
 */
export default function ForensicStackScene({
  originalSrc,
  processedSrc,
  heatmapSrc,
  suspiciousRegions = [],
  showOriginal,
  showProcessed,
  showHeatmap,
  showRegions,
  exploded,
}: ForensicStackSceneProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const stateRef = useRef({ showOriginal, showProcessed, showHeatmap, showRegions, exploded });
  const redrawRef = useRef<(() => void) | null>(null);
  const reducedMotion = usePrefersReducedMotion();
  const reducedRef = useRef(reducedMotion);
  const [fallback, setFallback] = useState<string | null>(null);

  useEffect(() => {
    stateRef.current = { showOriginal, showProcessed, showHeatmap, showRegions, exploded };
    redrawRef.current?.();
  }, [showOriginal, showProcessed, showHeatmap, showRegions, exploded]);

  useEffect(() => {
    reducedRef.current = reducedMotion;
    redrawRef.current?.();
  }, [reducedMotion]);

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    if (!isWebGLAvailable()) {
      Promise.resolve().then(() => setFallback("WebGL unavailable — use OVERLAY or ORIGINAL VS PROCESSED view."));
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
      Promise.resolve().then(() => setFallback("WebGL initialization failed — use 2D forensic views."));
      return;
    }

    const w = Math.max(container.clientWidth, 300);
    const h = Math.max(container.clientHeight, 320);
    renderer.setPixelRatio(getSafePixelRatio());
    renderer.setSize(w, h, false);
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.15;
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.domElement.style.width = "100%";
    renderer.domElement.style.height = "100%";
    renderer.domElement.style.display = "block";
    renderer.domElement.style.cursor = "grab";
    renderer.domElement.setAttribute("aria-hidden", "true");
    renderer.domElement.setAttribute("role", "presentation");
    container.appendChild(renderer.domElement);

    const maxAnisotropy = renderer.capabilities.getMaxAnisotropy();
    const scene = new THREE.Scene();
    const envTarget = createStudioEnvironment(renderer);
    scene.environment = envTarget.texture;

    const camera = new THREE.PerspectiveCamera(36, w / h, 0.1, 40);
    camera.position.set(0.3, 0.25, 7.6);

    scene.add(new THREE.HemisphereLight(0xe0f2fe, 0x0b1629, 1.25));
    const key = new THREE.DirectionalLight(0xffffff, 1.65);
    key.position.set(4, 5, 6);
    scene.add(key);

    const stackGroup = new THREE.Group();
    stackGroup.rotation.set(-0.14, -0.44, 0.03);
    scene.add(stackGroup);

    let disposed = false;
    let contextLost = false;
    let inView = true;
    let tabVisible = document.visibilityState === "visible";
    let rafId = 0;

    let layerOrig: THREE.Group | null = null;
    let layerProc: THREE.Group | null = null;
    let layerHeat: THREE.Group | null = null;
    let layerRoi: THREE.Group | null = null;

    const addLayer = (tex: THREE.Texture, frameColor: number, planeW: number, planeH: number, opacity: number, additive = false) => {
      const g = new THREE.Group();
      const geo = new THREE.PlaneGeometry(planeW, planeH);
      const mat = new THREE.MeshBasicMaterial({
        map: tex,
        transparent: opacity < 1 || additive,
        opacity,
        side: THREE.DoubleSide,
        depthWrite: !additive && opacity >= 0.99,
        blending: additive ? THREE.AdditiveBlending : THREE.NormalBlending,
      });
      g.add(new THREE.Mesh(geo, mat));
      const frameGeo = new THREE.EdgesGeometry(geo);
      g.add(new THREE.LineSegments(frameGeo, new THREE.LineBasicMaterial({ color: frameColor, transparent: true, opacity: 0.72 })));
      stackGroup.add(g);
      return g;
    };

    const initTextures = async () => {
      try {
        const origTex = await loadBlobTexture(originalSrc, maxAnisotropy);
        if (disposed) { origTex.dispose(); return; }
        const img = origTex.image as HTMLImageElement;
        const natW = img.naturalWidth || 1000;
        const natH = img.naturalHeight || 640;
        const aspect = natW / Math.max(natH, 1);
        const planeW = aspect >= 1 ? 4.0 : 4.0 * aspect;
        const planeH = aspect >= 1 ? 4.0 / aspect : 4.0;

        layerOrig = addLayer(origTex, AURELION_PALETTE.goldSoft, planeW, planeH, 1.0);

        if (processedSrc) {
          try {
            const pTex = await loadBlobTexture(processedSrc, maxAnisotropy);
            if (!disposed) {
              layerProc = addLayer(pTex, AURELION_PALETTE.teal, planeW, planeH, 0.92);
            } else {
              pTex.dispose();
            }
          } catch {}
        }

        if (heatmapSrc) {
          try {
            const hTex = await loadBlobTexture(heatmapSrc, maxAnisotropy);
            if (!disposed) {
              layerHeat = addLayer(hTex, AURELION_PALETTE.cyanBright, planeW, planeH, 0.72, true);
            } else {
              hTex.dispose();
            }
          } catch {}
        }

        if (suspiciousRegions.length > 0 && !disposed) {
          const roiTex = createRoiOverlayTexture(suspiciousRegions, natW, natH);
          layerRoi = addLayer(roiTex, AURELION_PALETTE.electricSoft, planeW, planeH, 0.95);
        }

        render(true);
      } catch {
        if (!disposed) {
          setFallback("Could not decode document image into WebGL textures. Use 2D forensic views.");
        }
      }
    };

    let dragging = false;
    let lastX = 0;
    let lastY = 0;
    let targetYaw = -0.44;
    let targetPitch = -0.14;

    const onDown = (e: PointerEvent) => {
      dragging = true;
      lastX = e.clientX;
      lastY = e.clientY;
      renderer.domElement.style.cursor = "grabbing";
    };
    const onMove = (e: PointerEvent) => {
      if (!dragging) return;
      targetYaw = THREE.MathUtils.clamp(targetYaw + (e.clientX - lastX) * 0.008, -1.35, 1.35);
      targetPitch = THREE.MathUtils.clamp(targetPitch + (e.clientY - lastY) * 0.006, -0.7, 0.7);
      lastX = e.clientX;
      lastY = e.clientY;
    };
    const onUp = () => {
      dragging = false;
      renderer.domElement.style.cursor = "grab";
    };

    renderer.domElement.addEventListener("pointerdown", onDown);
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);

    const onResize = () => {
      const nw = Math.max(container.clientWidth, 260);
      const nh = Math.max(container.clientHeight, 260);
      camera.aspect = nw / nh;
      camera.position.z = nw < 520 ? 9.2 : 7.6;
      camera.updateProjectionMatrix();
      renderer.setPixelRatio(getSafePixelRatio());
      renderer.setSize(nw, nh, false);
      render(false);
    };
    const ro = new ResizeObserver(onResize);
    ro.observe(container);

    const render = (instant = false) => {
      if (disposed || contextLost) return;
      const st = stateRef.current;
      const k = instant || reducedRef.current ? 1 : 0.12;
      const gap = st.exploded ? 0.68 : 0.05;

      let cursor = 0;
      if (layerOrig) {
        layerOrig.visible = st.showOriginal;
        if (st.showOriginal) {
          layerOrig.position.z = THREE.MathUtils.lerp(layerOrig.position.z, cursor, k);
          cursor += gap;
        }
      }
      if (layerProc) {
        layerProc.visible = st.showProcessed;
        if (st.showProcessed) {
          layerProc.position.z = THREE.MathUtils.lerp(layerProc.position.z, cursor, k);
          cursor += gap;
        }
      }
      if (layerHeat) {
        layerHeat.visible = st.showHeatmap;
        if (st.showHeatmap) {
          layerHeat.position.z = THREE.MathUtils.lerp(layerHeat.position.z, cursor, k);
          cursor += gap;
        }
      }
      if (layerRoi) {
        layerRoi.visible = st.showRegions;
        if (st.showRegions) {
          layerRoi.position.z = THREE.MathUtils.lerp(layerRoi.position.z, cursor, k);
        }
      }

      stackGroup.rotation.y = THREE.MathUtils.lerp(stackGroup.rotation.y, targetYaw, k);
      stackGroup.rotation.x = THREE.MathUtils.lerp(stackGroup.rotation.x, targetPitch, k);
      renderer.render(scene, camera);
    };

    const tick = () => {
      if (disposed || contextLost || !inView || !tabVisible) {
        rafId = 0;
        return;
      }
      render(false);
      if (!reducedRef.current) {
        rafId = requestAnimationFrame(tick);
      } else {
        rafId = 0;
      }
    };

    const start = () => {
      if (!rafId && !disposed && !contextLost && inView && tabVisible) {
        if (reducedRef.current) render(true);
        else rafId = requestAnimationFrame(tick);
      }
    };

    redrawRef.current = () => {
      if (reducedRef.current) render(true);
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
      setFallback("WebGL context lost — switch to 2D forensic views.");
    };
    renderer.domElement.addEventListener("webglcontextlost", onLost);

    void initTextures();
    start();

    return () => {
      disposed = true;
      redrawRef.current = null;
      if (rafId) cancelAnimationFrame(rafId);
      io.disconnect();
      ro.disconnect();
      document.removeEventListener("visibilitychange", onVis);
      renderer.domElement.removeEventListener("pointerdown", onDown);
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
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
  }, [originalSrc, processedSrc, heatmapSrc, suspiciousRegions]);

  if (fallback) {
    return (
      <div className="w-full min-h-[320px] flex items-center justify-center p-6 text-center text-xs font-mono text-[#9AA9BA]">
        {fallback}
      </div>
    );
  }

  return (
    <div
      ref={containerRef}
      className="relative w-full h-[360px] sm:h-[440px] select-none touch-pan-y"
      data-testid="forensic-3d-stack-canvas"
    />
  );
}
