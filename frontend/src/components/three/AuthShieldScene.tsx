"use client";

import React, { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import {
  AURELION_PALETTE,
  disposeObject3D,
  getSafePixelRatio,
  isWebGLAvailable,
} from "./webglSupport";
import { createParticleSpriteTexture } from "./documentTextures";
import { createBackdropGlowTexture, createStudioEnvironment } from "./studioEnvironment";
import { usePrefersReducedMotion } from "./usePrefersReducedMotion";

interface AuthShieldSceneProps {
  fallbackSrc: string;
  fallbackAlt: string;
  accent?: "cyan" | "gold" | "blue";
}

function makeShieldShape(): THREE.Shape {
  const s = new THREE.Shape();
  s.moveTo(0, 1.35);
  s.lineTo(1.05, 0.92);
  s.lineTo(0.92, -0.2);
  s.quadraticCurveTo(0.66, -0.96, 0, -1.32);
  s.quadraticCurveTo(-0.66, -0.96, -0.92, -0.2);
  s.lineTo(-1.05, 0.92);
  s.closePath();
  return s;
}

/**
 * Restrained 3D security-shield centerpiece for authentication brand panels.
 * Falls back cleanly to the official static SVG illustration when WebGL is inactive.
 */
export default function AuthShieldScene({
  fallbackSrc,
  fallbackAlt,
  accent = "cyan",
}: AuthShieldSceneProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [fallback, setFallback] = useState(false);
  const [isDesktopPanel, setIsDesktopPanel] = useState(false);
  const reducedMotion = usePrefersReducedMotion();
  const reducedRef = useRef(reducedMotion);

  useEffect(() => {
    reducedRef.current = reducedMotion;
  }, [reducedMotion]);

  useEffect(() => {
    const mq = window.matchMedia("(min-width: 1024px)");
    const sync = () => setIsDesktopPanel(mq.matches);
    sync();
    mq.addEventListener("change", sync);
    return () => mq.removeEventListener("change", sync);
  }, []);

  useEffect(() => {
    if (!isDesktopPanel) return;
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

    const accentHex =
      accent === "gold"
        ? AURELION_PALETTE.gold
        : accent === "blue"
        ? AURELION_PALETTE.electricSoft
        : AURELION_PALETTE.cyanBright;

    const w = Math.max(container.clientWidth, 260);
    const h = Math.max(container.clientHeight, 260);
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

    const scene = new THREE.Scene();
    const envTarget = createStudioEnvironment(renderer);
    scene.environment = envTarget.texture;

    const camera = new THREE.PerspectiveCamera(36, w / h, 0.1, 40);
    camera.position.set(0, 0.1, 6.2);

    scene.add(new THREE.HemisphereLight(0xa5f3fc, 0x0b1629, 1.1));
    const key = new THREE.DirectionalLight(0xeef6ff, 2.0);
    key.position.set(3.5, 4.5, 5.2);
    scene.add(key);
    const rim = new THREE.PointLight(accentHex, 18, 16, 1.6);
    rim.position.set(-3.2, 1.5, 2.4);
    scene.add(rim);
    const warm = new THREE.PointLight(AURELION_PALETTE.goldSoft, 12, 14, 1.8);
    warm.position.set(2.8, -1.6, 2.2);
    scene.add(warm);

    const glowTex = createBackdropGlowTexture(
      accent === "gold" ? "rgba(214, 179, 106, 0.24)" : "rgba(6, 182, 212, 0.26)",
      "rgba(59, 130, 246, 0.12)",
      "rgba(240, 217, 163, 0.14)"
    );
    const halo = new THREE.Mesh(
      new THREE.PlaneGeometry(7.2, 7.2),
      new THREE.MeshBasicMaterial({
        map: glowTex,
        transparent: true,
        depthWrite: false,
        blending: THREE.AdditiveBlending,
      })
    );
    halo.position.z = -1.8;
    scene.add(halo);

    const group = new THREE.Group();
    scene.add(group);

    // Outer beveled titanium shield
    const shape = makeShieldShape();
    const shieldGeo = new THREE.ExtrudeGeometry(shape, {
      depth: 0.2,
      bevelEnabled: true,
      bevelThickness: 0.06,
      bevelSize: 0.045,
      bevelSegments: 4,
      curveSegments: 20,
    });
    shieldGeo.center();
    const shieldMat = new THREE.MeshPhysicalMaterial({
      color: 0x0d1f36,
      metalness: 0.72,
      roughness: 0.22,
      clearcoat: 0.85,
      clearcoatRoughness: 0.12,
      envMapIntensity: 1.4,
    });
    group.add(new THREE.Mesh(shieldGeo, shieldMat));

    const rimEdges = new THREE.EdgesGeometry(shieldGeo, 22);
    group.add(
      new THREE.LineSegments(
        rimEdges,
        new THREE.LineBasicMaterial({
          color: AURELION_PALETTE.goldSoft,
          transparent: true,
          opacity: 0.72,
        })
      )
    );

    // Inner recessed holographic core
    const innerGeo = new THREE.OctahedronGeometry(0.46, 0);
    const innerMat = new THREE.MeshPhysicalMaterial({
      color: accentHex,
      emissive: accentHex,
      emissiveIntensity: 0.45,
      metalness: 0.45,
      roughness: 0.18,
      transparent: true,
      opacity: 0.9,
      envMapIntensity: 1.2,
    });
    const core = new THREE.Mesh(innerGeo, innerMat);
    core.position.z = 0.22;
    group.add(core);

    const tmpIco = new THREE.IcosahedronGeometry(0.68, 0);
    const coreWire = new THREE.LineSegments(
      new THREE.EdgesGeometry(tmpIco),
      new THREE.LineBasicMaterial({ color: AURELION_PALETTE.goldSoft, transparent: true, opacity: 0.48 })
    );
    tmpIco.dispose();
    coreWire.position.z = 0.22;
    group.add(coreWire);

    // Orbital telemetry rings
    const ring1 = new THREE.Mesh(
      new THREE.TorusGeometry(1.95, 0.012, 10, 96),
      new THREE.MeshBasicMaterial({ color: accentHex, transparent: true, opacity: 0.42 })
    );
    ring1.rotation.set(1.22, 0.3, 0);
    group.add(ring1);

    const ring2 = new THREE.Mesh(
      new THREE.TorusGeometry(1.62, 0.009, 8, 96),
      new THREE.MeshBasicMaterial({ color: AURELION_PALETTE.gold, transparent: true, opacity: 0.36 })
    );
    ring2.rotation.set(1.45, -0.45, 0.5);
    group.add(ring2);

    // Subtle 26-node ambient particle field
    const count = 26;
    const pos = new Float32Array(count * 3);
    for (let i = 0; i < count; i += 1) {
      const a = (i / count) * Math.PI * 2;
      const r = 1.9 + ((i * 7) % 10) * 0.14;
      pos[i * 3] = Math.cos(a) * r;
      pos[i * 3 + 1] = Math.sin(a * 1.4) * 1.85;
      pos[i * 3 + 2] = Math.sin(a) * 1.1 - 0.5;
    }
    const pGeo = new THREE.BufferGeometry();
    pGeo.setAttribute("position", new THREE.BufferAttribute(pos, 3));
    const sprite = createParticleSpriteTexture();
    const particles = new THREE.Points(
      pGeo,
      new THREE.PointsMaterial({
        color: accentHex,
        size: 0.16,
        map: sprite,
        transparent: true,
        opacity: 0.65,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
      })
    );
    scene.add(particles);

    let px = 0;
    let py = 0;
    const onPointerMove = (e: PointerEvent) => {
      px = (e.clientX / Math.max(window.innerWidth, 1) - 0.5) * 2;
      py = (e.clientY / Math.max(window.innerHeight, 1) - 0.5) * 2;
    };
    window.addEventListener("pointermove", onPointerMove, { passive: true });

    const onResize = () => {
      const nw = Math.max(container.clientWidth, 240);
      const nh = Math.max(container.clientHeight, 240);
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
      group.rotation.y = THREE.MathUtils.lerp(
        group.rotation.y,
        px * 0.22 + (animate ? Math.sin(t * 0.55) * 0.16 : -0.18),
        animate ? 0.06 : 1
      );
      group.rotation.x = THREE.MathUtils.lerp(
        group.rotation.x,
        py * 0.1 + (animate ? Math.cos(t * 0.45) * 0.05 : 0.04),
        animate ? 0.06 : 1
      );
      group.position.y = animate ? Math.sin(t * 0.9) * 0.08 : 0;
      if (animate) {
        core.rotation.y = t * 0.7;
        core.rotation.x = t * 0.35;
        coreWire.rotation.y = -t * 0.42;
        ring1.rotation.z = t * 0.18;
        ring2.rotation.z = -t * 0.14;
        particles.rotation.y = t * 0.06;
      }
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
      window.removeEventListener("pointermove", onPointerMove);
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
  }, [accent, isDesktopPanel]);

  if (fallback) {
    return (
      /* eslint-disable-next-line @next/next/no-img-element */
      <img
        src={fallbackSrc}
        alt={fallbackAlt}
        className="w-full max-w-[300px] xl:max-w-[340px] h-auto object-contain animate-aurelion-float"
      />
    );
  }

  return (
    <div
      ref={containerRef}
      className="relative w-full max-w-[360px] h-[290px] xl:h-[330px] pointer-events-none select-none"
      data-testid="aurelion-auth-shield-3d"
    />
  );
}
