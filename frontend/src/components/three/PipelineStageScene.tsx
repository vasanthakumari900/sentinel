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
import { createStagePanelTexture } from "./documentTextures";
import { createBackdropGlowTexture, createStudioEnvironment } from "./studioEnvironment";
import { usePrefersReducedMotion } from "./usePrefersReducedMotion";
import { PIPELINE_STAGES } from "./pipelineStages";

export type { PipelineStageMeta } from "./pipelineStages";
export { PIPELINE_STAGES } from "./pipelineStages";

interface PipelineStageSceneProps {
  activeStage: number;
  onSelectStage: (index: number) => void;
}

/**
 * Interactive 3D pipeline corridor depicting SENTINEL ID's seven real screening stages.
 * Schematic visualization only — contains zero fabricated live screening metrics.
 */
export default function PipelineStageScene({
  activeStage,
  onSelectStage,
}: PipelineStageSceneProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const activeStageRef = useRef(activeStage);
  const onSelectRef = useRef(onSelectStage);
  const redrawRef = useRef<(() => void) | null>(null);
  const reducedMotion = usePrefersReducedMotion();
  const reducedMotionRef = useRef(reducedMotion);
  const [webglActive, setWebglActive] = useState(true);

  useEffect(() => {
    activeStageRef.current = activeStage;
    redrawRef.current?.();
  }, [activeStage]);

  useEffect(() => {
    onSelectRef.current = onSelectStage;
  }, [onSelectStage]);

  useEffect(() => {
    reducedMotionRef.current = reducedMotion;
    redrawRef.current?.();
  }, [reducedMotion]);

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    if (!isWebGLAvailable()) {
      Promise.resolve().then(() => setWebglActive(false));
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
      Promise.resolve().then(() => setWebglActive(false));
      return;
    }

    const width = Math.max(container.clientWidth, 300);
    const height = Math.max(container.clientHeight, 250);
    const isMobileWidth = width < 640;
    renderer.setPixelRatio(getSafePixelRatio());
    renderer.setSize(width, height, false);
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.32;
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.domElement.style.width = "100%";
    renderer.domElement.style.height = "100%";
    renderer.domElement.style.display = "block";
    renderer.domElement.setAttribute("aria-hidden", "true");
    renderer.domElement.setAttribute("role", "presentation");
    container.appendChild(renderer.domElement);

    const maxAnisotropy = renderer.capabilities.getMaxAnisotropy();

    const scene = new THREE.Scene();
    scene.fog = new THREE.FogExp2(0x060d1c, 0.032);

    const envTarget = createStudioEnvironment(renderer);
    scene.environment = envTarget.texture;

    const camera = new THREE.PerspectiveCamera(isMobileWidth ? 42 : 38, width / height, 0.1, 80);
    camera.position.set(0, 1.65, isMobileWidth ? 7.1 : 9.4);

    scene.add(new THREE.HemisphereLight(0xa5f3fc, 0x0b1629, 1.18));
    const dirLight = new THREE.DirectionalLight(0xeef6ff, 1.85);
    dirLight.position.set(6, 8, 8);
    scene.add(dirLight);

    const accentPoint = new THREE.PointLight(AURELION_PALETTE.cyanBright, 22, 16, 1.5);
    accentPoint.position.set(0, 2.2, 2.6);
    scene.add(accentPoint);

    // Subtle atmospheric radial backplate tracking active stage
    const stageGlowTex = createBackdropGlowTexture(
      "rgba(34, 211, 238, 0.34)",
      "rgba(59, 130, 246, 0.17)",
      "rgba(240, 217, 163, 0.16)"
    );
    const stageGlow = new THREE.Mesh(
      new THREE.PlaneGeometry(8.5, 6.2),
      new THREE.MeshBasicMaterial({
        map: stageGlowTex,
        transparent: true,
        depthWrite: false,
        blending: THREE.AdditiveBlending,
      })
    );
    stageGlow.position.set(0, 0.8, -2.5);
    scene.add(stageGlow);

    // Subtle spatial floor grid with improved contrast on mobile & OLED displays
    const grid = new THREE.GridHelper(34, 34, 0x346496, 0x163050);
    grid.position.y = -1.65;
    (grid.material as THREE.Material).transparent = true;
    (grid.material as THREE.Material).opacity = 0.65;
    scene.add(grid);

    const count = PIPELINE_STAGES.length;
    const spacing = 2.65;
    const startX = -((count - 1) * spacing) / 2;

    const stagePositions: THREE.Vector3[] = [];
    const nodeGroups: THREE.Group[] = [];
    const nodeFrames: THREE.LineBasicMaterial[] = [];
    const nodeBackMats: THREE.MeshPhysicalMaterial[] = [];
    const artifactMeshes: THREE.Object3D[] = [];
    const hitTargets: THREE.Mesh[] = [];

    const slabGeo = new THREE.BoxGeometry(2.05, 1.38, 0.09);
    const panelGeo = new THREE.PlaneGeometry(1.98, 1.31);
    const edgeGeo = new THREE.EdgesGeometry(slabGeo);

    const createArtifact = (index: number, color: number): THREE.Object3D => {
      const mat = new THREE.MeshStandardMaterial({
        color,
        emissive: color,
        emissiveIntensity: 0.35,
        metalness: 0.65,
        roughness: 0.28,
        wireframe: index === 4,
      });

      switch (index) {
        case 0: // Original Document slab
          return new THREE.Mesh(new THREE.BoxGeometry(0.68, 0.44, 0.06), mat);
        case 1: {
          // Preprocessing warp frame
          const g = new THREE.Group();
          const tmpBox = new THREE.BoxGeometry(0.58, 0.58, 0.14);
          const wire = new THREE.LineSegments(
            new THREE.EdgesGeometry(tmpBox),
            new THREE.LineBasicMaterial({ color })
          );
          tmpBox.dispose();
          g.add(wire);
          g.add(new THREE.Mesh(new THREE.OctahedronGeometry(0.16, 0), mat));
          return g;
        }
        case 2: {
          // OCR glyph bars
          const g = new THREE.Group();
          for (let i = 0; i < 3; i += 1) {
            const bar = new THREE.Mesh(new THREE.BoxGeometry(0.68 - i * 0.12, 0.08, 0.06), mat);
            bar.position.y = (1 - i) * 0.18;
            g.add(bar);
          }
          return g;
        }
        case 3: {
          // Classification fan of 3 cards
          const g = new THREE.Group();
          for (let i = -1; i <= 1; i += 1) {
            const c = new THREE.Mesh(new THREE.BoxGeometry(0.38, 0.26, 0.03), mat);
            c.position.set(i * 0.24, Math.abs(i) * -0.05, i * 0.08);
            c.rotation.z = -i * 0.22;
            g.add(c);
          }
          return g;
        }
        case 4: // Forensic wireframe sphere
          return new THREE.Mesh(new THREE.IcosahedronGeometry(0.32, 1), mat);
        case 5: // Evidence assessment balance prism
          return new THREE.Mesh(new THREE.ConeGeometry(0.34, 0.62, 3), mat);
        default: {
          // Final decision triad crystal
          const g = new THREE.Group();
          const colors = [AURELION_PALETTE.success, AURELION_PALETTE.review, AURELION_PALETTE.danger];
          for (let i = 0; i < 3; i += 1) {
            const orb = new THREE.Mesh(
              new THREE.OctahedronGeometry(0.16, 0),
              new THREE.MeshStandardMaterial({
                color: colors[i],
                emissive: colors[i],
                emissiveIntensity: 0.3,
                metalness: 0.5,
                roughness: 0.3,
              })
            );
            orb.position.set((i - 1) * 0.32, i === 1 ? 0.14 : -0.06, 0);
            g.add(orb);
          }
          return g;
        }
      }
    };

    for (let i = 0; i < count; i += 1) {
      const stage = PIPELINE_STAGES[i];
      const x = startX + i * spacing;
      const z = -Math.pow((i - 3) * 0.62, 2) * 0.48;
      const pos = new THREE.Vector3(x, 0.2, z);
      stagePositions.push(pos);

      const group = new THREE.Group();
      group.position.copy(pos);
      group.rotation.y = (3 - i) * 0.095;

      const backMat = new THREE.MeshPhysicalMaterial({
        color: 0x0b1628,
        metalness: 0.55,
        roughness: 0.3,
        transparent: true,
        opacity: 0.92,
      });
      nodeBackMats.push(backMat);
      const slab = new THREE.Mesh(slabGeo, backMat);
      slab.userData = { stageIndex: i };
      group.add(slab);
      hitTargets.push(slab);

      const tex = createStagePanelTexture(
        `STAGE ${stage.step}`,
        stage.shortTitle.toUpperCase(),
        stage.accentHex,
        maxAnisotropy
      );
      const faceMat = new THREE.MeshBasicMaterial({ map: tex });
      const face = new THREE.Mesh(panelGeo, faceMat);
      face.position.z = 0.048;
      face.userData = { stageIndex: i };
      group.add(face);
      hitTargets.push(face);

      const frameMat = new THREE.LineBasicMaterial({
        color: stage.accentColor,
        transparent: true,
        opacity: i === activeStageRef.current ? 0.95 : 0.36,
      });
      nodeFrames.push(frameMat);
      group.add(new THREE.LineSegments(edgeGeo, frameMat));

      // Pedestal pillar down to floor grid
      const pillarGeo = new THREE.CylinderGeometry(0.03, 0.08, 1.15, 8);
      const pillarMat = new THREE.MeshBasicMaterial({
        color: stage.accentColor,
        transparent: true,
        opacity: 0.26,
      });
      const pillar = new THREE.Mesh(pillarGeo, pillarMat);
      pillar.position.y = -1.26;
      group.add(pillar);

      // Bespoke hovering 3D artifact crown above monolith
      const artifact = createArtifact(i, stage.accentColor);
      artifact.position.set(0, 1.32, 0.06);
      group.add(artifact);
      artifactMeshes.push(artifact);

      scene.add(group);
      nodeGroups.push(group);
    }

    // Illuminated connecting spline curve + signal pulses flowing Stage 01 → 07
    const spline = new THREE.CatmullRomCurve3(
      stagePositions.map((p) => new THREE.Vector3(p.x, p.y - 0.96, p.z))
    );
    const tubeGeo = new THREE.TubeGeometry(spline, 96, 0.025, 8, false);
    const tubeMat = new THREE.MeshBasicMaterial({
      color: AURELION_PALETTE.cyan,
      transparent: true,
      opacity: 0.42,
    });
    scene.add(new THREE.Mesh(tubeGeo, tubeMat));

    const pulseCount = 4;
    const pulseGeo = new THREE.SphereGeometry(0.08, 12, 12);
    const pulseMat = new THREE.MeshBasicMaterial({
      color: AURELION_PALETTE.cyanBright,
      transparent: true,
      opacity: 0.92,
    });
    const pulses: THREE.Mesh[] = [];
    for (let i = 0; i < pulseCount; i += 1) {
      const m = new THREE.Mesh(pulseGeo, pulseMat);
      scene.add(m);
      pulses.push(m);
    }

    // Active stage floor focus halo ring
    const focusRingGeo = new THREE.RingGeometry(0.95, 1.18, 48);
    const focusRingMat = new THREE.MeshBasicMaterial({
      color: AURELION_PALETTE.cyanBright,
      transparent: true,
      opacity: 0.34,
      side: THREE.DoubleSide,
    });
    const focusRing = new THREE.Mesh(focusRingGeo, focusRingMat);
    focusRing.rotation.x = -Math.PI / 2;
    focusRing.position.set(stagePositions[activeStageRef.current].x, -1.62, stagePositions[activeStageRef.current].z);
    scene.add(focusRing);

    // Raycaster for clicking directly on 3D monoliths
    const raycaster = new THREE.Raycaster();
    const pointer = new THREE.Vector2();

    const getHitStage = (e: PointerEvent): number | null => {
      const rect = renderer.domElement.getBoundingClientRect();
      if (!rect.width || !rect.height) return null;
      pointer.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
      pointer.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
      raycaster.setFromCamera(pointer, camera);
      const hits = raycaster.intersectObjects(hitTargets, false);
      if (hits.length > 0 && typeof hits[0].object.userData.stageIndex === "number") {
        return hits[0].object.userData.stageIndex as number;
      }
      return null;
    };

    const onPointerClick = (e: PointerEvent) => {
      const hit = getHitStage(e);
      if (hit !== null) {
        onSelectRef.current(hit);
      }
    };

    const onPointerMove = (e: PointerEvent) => {
      const hit = getHitStage(e);
      renderer.domElement.style.cursor = hit !== null ? "pointer" : "default";
    };

    renderer.domElement.addEventListener("pointerdown", onPointerClick);
    renderer.domElement.addEventListener("pointermove", onPointerMove);

    const handleResize = () => {
      const w = Math.max(container.clientWidth, 260);
      const h = Math.max(container.clientHeight, 240);
      camera.fov = w < 640 ? 42 : 38;
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      renderer.setPixelRatio(getSafePixelRatio());
      renderer.setSize(w, h, false);
    };
    const resizeObserver = new ResizeObserver(handleResize);
    resizeObserver.observe(container);

    let inView = true;
    let tabVisible = document.visibilityState === "visible";
    let contextLost = false;
    let rafId = 0;
    let disposed = false;

    const clock = new THREE.Clock();
    let lookTargetX = stagePositions[activeStageRef.current].x;

    const renderFrame = (elapsed: number, animate: boolean) => {
      const idx = THREE.MathUtils.clamp(activeStageRef.current, 0, count - 1);
      const targetPos = stagePositions[idx];
      const w = Math.max(container.clientWidth, 260);
      const compact = w < 640;
      const zoomZ = compact ? 6.15 : w < 1024 ? 8.4 : 9.0;
      const desiredCamX = compact ? targetPos.x : targetPos.x * 0.86;
      const desiredLookX = compact ? targetPos.x : targetPos.x * 0.86;

      const lerpFactor = animate ? 0.09 : 1;
      camera.position.x = THREE.MathUtils.lerp(camera.position.x, desiredCamX, lerpFactor);
      camera.position.z = THREE.MathUtils.lerp(camera.position.z, zoomZ, lerpFactor);
      camera.position.y = THREE.MathUtils.lerp(camera.position.y, compact ? 1.2 : 1.65, lerpFactor);

      lookTargetX = THREE.MathUtils.lerp(lookTargetX, desiredLookX, lerpFactor);
      camera.lookAt(lookTargetX, compact ? 0.3 : 0.25, targetPos.z - 0.5);

      accentPoint.position.x = THREE.MathUtils.lerp(accentPoint.position.x, targetPos.x, lerpFactor);
      accentPoint.color.setHex(PIPELINE_STAGES[idx].accentColor);

      stageGlow.position.x = THREE.MathUtils.lerp(stageGlow.position.x, targetPos.x, lerpFactor);
      stageGlow.position.z = THREE.MathUtils.lerp(stageGlow.position.z, targetPos.z - 2.4, lerpFactor);

      focusRing.position.x = THREE.MathUtils.lerp(focusRing.position.x, targetPos.x, lerpFactor);
      focusRing.position.z = THREE.MathUtils.lerp(focusRing.position.z, targetPos.z, lerpFactor);
      focusRingMat.color.setHex(PIPELINE_STAGES[idx].accentColor);

      for (let i = 0; i < count; i += 1) {
        const isActive = i === idx;
        const g = nodeGroups[i];
        const base = stagePositions[i];
        const lift = isActive ? 0.42 : 0;
        const scale = isActive ? 1.1 : 0.94;
        g.position.y = THREE.MathUtils.lerp(
          g.position.y,
          base.y + lift + (animate ? Math.sin(elapsed * 1.1 + i * 0.8) * 0.045 : 0),
          lerpFactor
        );
        g.scale.x = THREE.MathUtils.lerp(g.scale.x, scale, lerpFactor);
        g.scale.y = THREE.MathUtils.lerp(g.scale.y, scale, lerpFactor);
        g.scale.z = THREE.MathUtils.lerp(g.scale.z, scale, lerpFactor);
        nodeFrames[i].opacity = THREE.MathUtils.lerp(nodeFrames[i].opacity, isActive ? 0.98 : 0.34, lerpFactor);
        nodeBackMats[i].emissive.setHex(isActive ? PIPELINE_STAGES[i].accentColor : 0x000000);
        nodeBackMats[i].emissiveIntensity = isActive ? 0.16 : 0;

        const art = artifactMeshes[i];
        if (animate) {
          art.rotation.y = elapsed * (isActive ? 1.1 : 0.45) + i;
          art.rotation.x = Math.sin(elapsed * 0.6 + i) * 0.22;
        }
      }

      if (animate) {
        for (let p = 0; p < pulseCount; p += 1) {
          const t = (elapsed * 0.16 + p / pulseCount) % 1;
          spline.getPointAt(t, pulses[p].position);
        }
      } else {
        for (let p = 0; p < pulseCount; p += 1) {
          spline.getPointAt(p / pulseCount, pulses[p].position);
        }
      }

      renderer.render(scene, camera);
    };

    renderFrame(0, !reducedMotionRef.current);

    const tick = () => {
      if (disposed || contextLost || !inView || !tabVisible) {
        rafId = 0;
        return;
      }
      renderFrame(clock.getElapsedTime(), !reducedMotionRef.current);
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
      setWebglActive(false);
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
      renderer.domElement.removeEventListener("pointerdown", onPointerClick);
      renderer.domElement.removeEventListener("pointermove", onPointerMove);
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
  }, []);

  if (!webglActive) {
    return (
      <div
        className="w-full rounded-2xl aurelion-glass p-6 sm:p-8 flex flex-col items-center justify-center gap-3 min-h-[220px]"
        data-testid="aurelion-pipeline-fallback"
      >
        <div className="text-xs font-mono uppercase tracking-[0.18em] text-[#22D3EE]">
          Schematic 7-Stage Pipeline (2D Fallback)
        </div>
        <div className="flex flex-wrap items-center justify-center gap-2 max-w-4xl">
          {PIPELINE_STAGES.map((stage, i) => {
            const active = i === activeStage;
            return (
              <button
                key={stage.step}
                type="button"
                onClick={() => onSelectStage(i)}
                className={`px-3 py-1.5 rounded-lg border text-xs font-mono transition-colors ${
                  active
                    ? "bg-[#10243C] border-[#22D3EE]/70 text-[#E0F7FA]"
                    : "bg-[#070D19] border-[#1B2D45] text-[#9AA9BA]"
                }`}
              >
                {stage.step} {stage.shortTitle}
              </button>
            );
          })}
        </div>
      </div>
    );
  }

  return (
    <div
      ref={containerRef}
      className="relative w-full h-[260px] sm:h-[340px] lg:h-[400px] rounded-2xl overflow-hidden border border-[#22D3EE]/25"
      style={{
        background:
          "radial-gradient(64% 64% at 50% 48%, #0D233D 0%, #071324 62%, #050B16 100%)",
      }}
      data-testid="aurelion-pipeline-3d-canvas"
    />
  );
}
