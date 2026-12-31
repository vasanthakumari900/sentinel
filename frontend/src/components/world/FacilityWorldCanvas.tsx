"use client";

import React, { useEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { EffectComposer } from "three/examples/jsm/postprocessing/EffectComposer.js";
import { RenderPass } from "three/examples/jsm/postprocessing/RenderPass.js";
import { UnrealBloomPass } from "three/examples/jsm/postprocessing/UnrealBloomPass.js";
import { OutputPass } from "three/examples/jsm/postprocessing/OutputPass.js";
import { disposeObject3D, getSafePixelRatio, isWebGLAvailable } from "@/components/three/webglSupport";
import { createStudioEnvironment } from "@/components/three/studioEnvironment";
import { usePrefersReducedMotion } from "@/components/three/usePrefersReducedMotion";
import { useFacilityWorld } from "./FacilityWorldContext";
import { createArchitecturalDome, createFacilityMaterialSet } from "./facilityMaterials";
import { BuiltRoom, buildFacilityRoom } from "./facilityRooms";
import { FacilityRoomData, FacilityRoomId } from "./types";

function computeRoomStructKey(room: FacilityRoomId | null, data: FacilityRoomData): string {
  if (!room) return "none";
  switch (room) {
    case "command": {
      const c = data.command;
      return `cmd:${c?.totalCases ?? -1}:${c?.processedCases ?? -1}:${(c?.stations || []).map((s) => `${s.id}:${s.metric}`).join(",")}`;
    }
    case "screening": {
      const s = data.screening;
      return `scr:${s?.previewUrl || ""}:${s?.filename || ""}:${s?.sha256Short || ""}`;
    }
    case "forensics": {
      const f = data.forensics;
      return `for:${f?.mode || "methodology"}:${f?.caseId || ""}:${(f?.layers || []).map((l) => `${l.id}:${l.status}:${l.imageUrl || ""}:${l.regions?.length ?? 0}`).join(",")}:${(f?.trustNodes || []).map((n) => n.key + n.status + n.scoreText).join(",")}`;
    }
    case "verify": {
      const hex = (data.verify?.sha256 || "").replace(/[^0-9a-fA-F]/g, "").slice(0, 16);
      return `ver:${hex}`;
    }
    case "ledger": {
      const l = data.ledger;
      return `led:${(l?.blocks || []).slice(0, 20).map((b) => `${b.seq}:${b.status}`).join(",")}`;
    }
    case "analytics": {
      const a = data.analytics;
      return `ana:${a?.totalCompleted ?? -1}:${a?.meanScoreLabel || ""}:${(a?.towers || []).map((t) => `${t.key}:${t.count}`).join(",")}:${(a?.lifecycle || []).map((l) => `${l.label}:${l.count}`).join(",")}:${(a?.timelinePoints || []).map((p) => `${p.date}:${p.count}`).join(",")}`;
    }
    case "timeline": {
      const t = data.timeline;
      return `tl:${t?.variant || "history"}:${t?.chainValid ?? "n"}:${(t?.events || []).slice(0, 18).map((e) => `${e.id}:${e.tone}:${e.statusLabel || ""}`).join(",")}`;
    }
    case "settings": {
      const s = data.settings;
      return `set:${s?.mfaEnabled ? 1 : 0}:${(s?.stations || []).map((x) => `${x.id}:${x.ok ? 1 : 0}:${x.statusText}`).join(",")}`;
    }
  }
}

/**
 * ONE persistent, full-viewport Three.js Facility World Renderer.
 * Features:
 * - Intelligent camera.setViewOffset framing around the floating right HUD drawer
 * - Restrained selective bloom (EffectComposer + UnrealBloomPass + OutputPass, safe fallback)
 * - Universal click-to-focus & OVERVIEW / CLOSE-UP / RESET VIEW presets
 * - Live pointer hover tooltips without React thrash
 * - Skips WebGL entirely in Classic 2D View mode
 */
export default function FacilityWorldCanvas() {
  const {
    activeRoom,
    isWorldRoute,
    viewMode,
    hudMode,
    roomData,
    selectedItemId,
    emitSelect,
    cameraPreset,
    cameraPresetNonce,
    setHoverTooltip,
    setWebglFailed,
    webglFailed,
  } = useFacilityWorld();

  const shouldRender3D = isWorldRoute && viewMode === "immersive3d";
  const containerRef = useRef<HTMLDivElement | null>(null);
  const reducedMotion = usePrefersReducedMotion();

  const activeRoomRef = useRef<FacilityRoomId | null>(activeRoom);
  const roomDataRef = useRef<FacilityRoomData>(roomData);
  const selectedRef = useRef<string | null>(selectedItemId);
  const emitSelectRef = useRef(emitSelect);
  const reducedRef = useRef(reducedMotion);
  const hudModeRef = useRef(hudMode);
  const setTooltipRef = useRef(setHoverTooltip);

  useEffect(() => { activeRoomRef.current = activeRoom; }, [activeRoom]);
  useEffect(() => { roomDataRef.current = roomData; }, [roomData]);
  useEffect(() => { selectedRef.current = selectedItemId; }, [selectedItemId]);
  useEffect(() => { emitSelectRef.current = emitSelect; }, [emitSelect]);
  useEffect(() => { reducedRef.current = reducedMotion; }, [reducedMotion]);
  useEffect(() => { hudModeRef.current = hudMode; }, [hudMode]);
  useEffect(() => { setTooltipRef.current = setHoverTooltip; }, [setHoverTooltip]);

  const structKey = useMemo(() => computeRoomStructKey(activeRoom, roomData), [activeRoom, roomData]);

  const engineRef = useRef<{
    mountRoom: (room: FacilityRoomId, data: FacilityRoomData) => void;
    applyPreset: (preset: "overview" | "closeup" | "reset") => void;
  } | null>(null);

  // Initialize persistent WebGL renderer + restrained bloom composer
  useEffect(() => {
    if (!shouldRender3D || webglFailed) return;
    const container = containerRef.current;
    if (!container) return;

    if (!isWebGLAvailable()) {
      Promise.resolve().then(() => setWebglFailed(true));
      return;
    }

    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({
        antialias: true,
        alpha: false,
        powerPreference: "high-performance",
      });
    } catch {
      Promise.resolve().then(() => setWebglFailed(true));
      return;
    }

    let vw = Math.max(container.clientWidth, 320);
    let vh = Math.max(container.clientHeight, 320);
    renderer.setPixelRatio(getSafePixelRatio());
    renderer.setSize(vw, vh, false);
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.08;
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.domElement.style.width = "100%";
    renderer.domElement.style.height = "100%";
    renderer.domElement.style.display = "block";
    renderer.domElement.style.touchAction = "none";
    renderer.domElement.setAttribute("aria-hidden", "true");
    renderer.domElement.setAttribute("role", "presentation");
    container.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    scene.background = new THREE.Color(0x040812);
    scene.fog = new THREE.FogExp2(0x050d1c, 0.02);

    const envTarget = createStudioEnvironment(renderer);
    scene.environment = envTarget.texture;
    const dome = createArchitecturalDome();
    scene.add(dome);
    const mats = createFacilityMaterialSet();

    scene.add(new THREE.HemisphereLight(0xbce8ff, 0x050c18, 1.0));
    const key = new THREE.DirectionalLight(0xf1f5f9, 1.72);
    key.position.set(10, 18, 14);
    scene.add(key);
    const rim = new THREE.DirectionalLight(0x22d3ee, 0.78);
    rim.position.set(-14, 10, -12);
    scene.add(rim);

    const camera = new THREE.PerspectiveCamera(44, vw / vh, 0.2, 110);
    camera.position.set(0, 5.9, 14.5);

    // Restrained selective bloom composer (safe fallback to standard render if unsupported)
    let composer: EffectComposer | null = null;
    let bloomPass: UnrealBloomPass | null = null;
    try {
      composer = new EffectComposer(renderer);
      composer.addPass(new RenderPass(scene, camera));
      bloomPass = new UnrealBloomPass(new THREE.Vector2(vw, vh), 0.13, 0.22, 0.96);
      composer.addPass(bloomPass);
      composer.addPass(new OutputPass());
    } catch {
      composer = null;
      bloomPass = null;
    }

    const curTarget = new THREE.Vector3(0, 2.1, -0.4);
    const goalPos = camera.position.clone();
    const goalTarget = curTarget.clone();
    let activeFocusTarget: THREE.Vector3 | null = null;
    let activeFocusOffset: THREE.Vector3 | null = null;

    let currentRoom: BuiltRoom | null = null;
    let userYawOffset = 0;
    let userPitchOffset = 0;
    let userZoomScale = 1.0;
    let curViewOffsetX = 0;
    let dragging = false;
    let movedDist = 0;
    let lx = 0;
    let ly = 0;
    let hoveredId: string | null = null;
    let lastTipKey = "";

    const raycaster = new THREE.Raycaster();
    const ndc = new THREE.Vector2();

    const hitPickable = (cx: number, cy: number): THREE.Object3D | null => {
      if (!currentRoom || currentRoom.pickables.length === 0) return null;
      const rect = renderer.domElement.getBoundingClientRect();
      ndc.x = ((cx - rect.left) / rect.width) * 2 - 1;
      ndc.y = -((cy - rect.top) / rect.height) * 2 + 1;
      raycaster.setFromCamera(ndc, camera);
      const hits = raycaster.intersectObjects(currentRoom.pickables, false);
      return hits.length > 0 ? hits[0].object : null;
    };

    const onDown = (e: PointerEvent) => {
      dragging = true;
      movedDist = 0;
      lx = e.clientX;
      ly = e.clientY;
    };
    const onMove = (e: PointerEvent) => {
      if (dragging) {
        const dx = e.clientX - lx;
        const dy = e.clientY - ly;
        movedDist += Math.hypot(dx, dy);
        userYawOffset -= dx * 0.0045;
        userPitchOffset = THREE.MathUtils.clamp(userPitchOffset + dy * 0.0032, -0.25, 0.42);
        lx = e.clientX;
        ly = e.clientY;
        if (lastTipKey) {
          lastTipKey = "";
          setTooltipRef.current(null);
        }
      } else {
        const obj = hitPickable(e.clientX, e.clientY);
        const hId = (obj?.userData?.pickId as string) || null;
        hoveredId = hId;
        renderer.domElement.style.cursor = hId ? "pointer" : "grab";
        if (obj && obj.userData?.tooltipTitle) {
          const tipKey = `${hId}:${Math.round(e.clientX / 8)}:${Math.round(e.clientY / 8)}`;
          if (tipKey !== lastTipKey) {
            lastTipKey = tipKey;
            setTooltipRef.current({
              title: String(obj.userData.tooltipTitle),
              sub: obj.userData.tooltipSub ? String(obj.userData.tooltipSub) : undefined,
              x: e.clientX,
              y: e.clientY,
            });
          }
        } else if (lastTipKey) {
          lastTipKey = "";
          setTooltipRef.current(null);
        }
      }
    };
    const onUp = (e: PointerEvent) => {
      if (dragging && movedDist < 7) {
        const obj = hitPickable(e.clientX, e.clientY);
        if (obj?.userData?.pickId) {
          emitSelectRef.current(String(obj.userData.pickId));
          if (obj.userData.focusTarget instanceof THREE.Vector3) {
            activeFocusTarget = obj.userData.focusTarget.clone();
            activeFocusOffset =
              obj.userData.focusOffset instanceof THREE.Vector3
                ? obj.userData.focusOffset.clone()
                : new THREE.Vector3(0, 1.4, 4.6);
            userYawOffset = 0;
            userPitchOffset = 0;
            userZoomScale = 1.0;
          }
        }
      }
      dragging = false;
      renderer.domElement.style.cursor = hoveredId ? "pointer" : "grab";
    };
    const onWheel = (e: WheelEvent) => {
      if (e.target !== renderer.domElement) return;
      userZoomScale = THREE.MathUtils.clamp(userZoomScale + e.deltaY * 0.00055, 0.55, 1.55);
    };

    renderer.domElement.addEventListener("pointerdown", onDown);
    window.addEventListener("pointermove", onMove, { passive: true });
    window.addEventListener("pointerup", onUp);
    renderer.domElement.addEventListener("wheel", onWheel, { passive: true });

    const disposeCurrentRoom = () => {
      if (!currentRoom) return;
      currentRoom.dispose?.();
      scene.remove(currentRoom.group);
      const sharedMats = new Set<THREE.Material>([
        mats.floorMat,
        mats.titaniumMat,
        mats.obsidianMetalMat,
        mats.brassMat,
        mats.glassWallMat,
      ]);
      const geos = new Set<THREE.BufferGeometry>();
      const localMats = new Set<THREE.Material>();
      const localTex = new Set<THREE.Texture>();
      currentRoom.group.traverse((obj) => {
        const m = obj as { geometry?: THREE.BufferGeometry; material?: THREE.Material | THREE.Material[] };
        if (m.geometry && typeof m.geometry.dispose === "function") geos.add(m.geometry);
        if (m.material) {
          const arr = Array.isArray(m.material) ? m.material : [m.material];
          for (const mat of arr) {
            if (!sharedMats.has(mat)) {
              localMats.add(mat);
              const rec = mat as unknown as Record<string, unknown>;
              const map = rec.map;
              if (map && typeof (map as THREE.Texture).dispose === "function") {
                localTex.add(map as THREE.Texture);
              }
            }
          }
        }
      });
      for (const tex of localTex) tex.dispose();
      for (const mat of localMats) mat.dispose();
      for (const geo of geos) geo.dispose();
      currentRoom = null;
    };

    let lastRoomId: FacilityRoomId | null = null;
    const mountRoom = (id: FacilityRoomId, data: FacilityRoomData) => {
      const sameRoom = lastRoomId === id;
      disposeCurrentRoom();
      const built = buildFacilityRoom(id, mats, data);
      currentRoom = built;
      scene.add(built.group);
      goalPos.copy(built.cameraPos);
      goalTarget.copy(built.cameraTarget);
      if (!sameRoom) {
        activeFocusTarget = null;
        activeFocusOffset = null;
        userYawOffset = 0;
        userPitchOffset = 0;
        userZoomScale = 1.0;
        setTooltipRef.current(null);
        lastTipKey = "";
        if (!reducedRef.current) {
          camera.position.set(built.cameraPos.x - 0.8, built.cameraPos.y + 1.4, built.cameraPos.z + 1.6);
        } else {
          camera.position.copy(built.cameraPos);
          curTarget.copy(built.cameraTarget);
        }
        lastRoomId = id;
      }
      renderFrame(clock.getElapsedTime(), !reducedRef.current);
    };

    const applyPreset = (preset: "overview" | "closeup" | "reset") => {
      if (!currentRoom) return;
      if (preset === "overview") {
        activeFocusTarget = null;
        activeFocusOffset = null;
        userYawOffset = 0;
        userPitchOffset = 0.08;
        userZoomScale = 1.24;
      } else if (preset === "closeup") {
        userZoomScale = 0.62;
        userPitchOffset = -0.06;
      } else {
        activeFocusTarget = null;
        activeFocusOffset = null;
        userYawOffset = 0;
        userPitchOffset = 0;
        userZoomScale = 1.0;
      }
      if (reducedRef.current) {
        renderFrame(0, false);
      }
    };

    const clock = new THREE.Clock();
    const orbitVec = new THREE.Vector3();

    const renderFrame = (t: number, animate: boolean) => {
      // Intelligent camera.setViewOffset framing around the right DOCKED drawer (zero hidden stations!)
      const isDockedDesktop = hudModeRef.current === "docked" && vw >= 1024;
      const targetOffsetX = isDockedDesktop ? Math.round((vw >= 1280 ? 485 : 435) * 0.5) : 0;
      curViewOffsetX = THREE.MathUtils.lerp(curViewOffsetX, targetOffsetX, animate ? 0.12 : 1);
      if (Math.abs(curViewOffsetX) > 0.5) {
        camera.setViewOffset(vw, vh, curViewOffsetX, 0, vw, vh);
      } else {
        camera.clearViewOffset();
      }

      if (currentRoom) {
        const baseTarget = activeFocusTarget ? activeFocusTarget.clone() : goalTarget.clone();
        const basePos = activeFocusTarget && activeFocusOffset
          ? activeFocusTarget.clone().add(activeFocusOffset)
          : goalPos.clone();

        if (!activeFocusTarget && currentRoom.id === "ledger") {
          const selIdx = roomDataRef.current.ledger?.selectedIndex ?? 0;
          const tx = Math.max(0, Math.min(19, selIdx)) * 3.2;
          baseTarget.x += tx;
          basePos.x += tx;
        }

        curTarget.lerp(baseTarget, animate ? 0.085 : 1);
        orbitVec.subVectors(basePos, baseTarget);
        const radius = orbitVec.length() * userZoomScale;
        const baseYaw = Math.atan2(orbitVec.x, orbitVec.z);
        const basePitch = Math.asin(THREE.MathUtils.clamp(orbitVec.y / Math.max(orbitVec.length(), 0.001), -0.9, 0.9));
        const sway = animate && !dragging && !activeFocusTarget ? Math.sin(t * 0.15) * 0.05 : 0;
        const yaw = baseYaw + userYawOffset + sway;
        const pitch = THREE.MathUtils.clamp(basePitch + userPitchOffset, 0.06, 1.05);

        const desiredPos = new THREE.Vector3(
          curTarget.x + Math.sin(yaw) * Math.cos(pitch) * radius,
          Math.max(1.1, curTarget.y + Math.sin(pitch) * radius),
          curTarget.z + Math.cos(yaw) * Math.cos(pitch) * radius
        );
        camera.position.lerp(desiredPos, animate ? 0.09 : 1);
        camera.lookAt(curTarget);
        currentRoom.update(t, animate, selectedRef.current, hoveredId, roomDataRef.current);
      }

      if (composer) {
        composer.render();
      } else {
        renderer.render(scene, camera);
      }
    };

    engineRef.current = { mountRoom, applyPreset };

    if (activeRoomRef.current) {
      mountRoom(activeRoomRef.current, roomDataRef.current);
    }

    const ro = new ResizeObserver(() => {
      vw = Math.max(container.clientWidth, 320);
      vh = Math.max(container.clientHeight, 320);
      camera.aspect = vw / vh;
      camera.updateProjectionMatrix();
      renderer.setPixelRatio(getSafePixelRatio());
      renderer.setSize(vw, vh, false);
      if (composer) composer.setSize(vw, vh);
      if (bloomPass) bloomPass.resolution.set(vw, vh);
    });
    ro.observe(container);

    let disposed = false;
    let lost = false;
    let tabVis = document.visibilityState === "visible";
    let rafId = 0;

    const tick = () => {
      if (disposed || lost || !tabVis || reducedRef.current) {
        rafId = 0;
        return;
      }
      renderFrame(clock.getElapsedTime(), true);
      rafId = requestAnimationFrame(tick);
    };
    const start = () => {
      if (!rafId && !disposed && !lost && tabVis && !reducedRef.current) {
        rafId = requestAnimationFrame(tick);
      }
    };

    const onVis = () => {
      tabVis = document.visibilityState === "visible";
      if (tabVis) start();
    };
    document.addEventListener("visibilitychange", onVis);

    const onLost = (e: Event) => {
      e.preventDefault();
      lost = true;
      if (rafId) cancelAnimationFrame(rafId);
      setWebglFailed(true);
    };
    renderer.domElement.addEventListener("webglcontextlost", onLost);
    start();

    return () => {
      disposed = true;
      engineRef.current = null;
      if (rafId) cancelAnimationFrame(rafId);
      ro.disconnect();
      document.removeEventListener("visibilitychange", onVis);
      renderer.domElement.removeEventListener("pointerdown", onDown);
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
      renderer.domElement.removeEventListener("wheel", onWheel);
      renderer.domElement.removeEventListener("webglcontextlost", onLost);
      setTooltipRef.current(null);
      disposeCurrentRoom();
      scene.environment = null;
      envTarget.dispose();
      disposeObject3D(dome);
      mats.dispose();
      if (composer) composer.dispose();
      renderer.dispose();
      renderer.forceContextLoss();
      if (renderer.domElement.parentNode === container) {
        container.removeChild(renderer.domElement);
      }
    };
  }, [shouldRender3D, webglFailed, setWebglFailed]);

  useEffect(() => {
    if (!engineRef.current || !activeRoom) return;
    engineRef.current.mountRoom(activeRoom, roomDataRef.current);
  }, [activeRoom, structKey]);

  useEffect(() => {
    if (cameraPresetNonce === 0 || !engineRef.current) return;
    engineRef.current.applyPreset(cameraPreset);
  }, [cameraPreset, cameraPresetNonce]);

  if (!shouldRender3D) return null;

  if (webglFailed) {
    return (
      <div
        data-testid="aurelion-3d-fallback"
        aria-hidden="true"
        className="fixed inset-0 z-0 aurelion-3d-stage-bg pointer-events-none"
      >
        <div className="absolute inset-0 aurelion-depth-grid opacity-70" />
      </div>
    );
  }

  return (
    <div
      ref={containerRef}
      data-testid="facility-world-canvas"
      className="fixed inset-0 z-0 w-screen h-screen bg-[#040812]"
    />
  );
}
