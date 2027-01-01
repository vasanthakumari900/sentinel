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
      return `cmd:${c?.totalCases ?? -1}:${c?.processedCases ?? -1}:${c?.pendingCases ?? -1}:${c?.ledgerCount ?? -1}:${c?.systemLine || ""}:${(c?.riskBars || []).map((b) => `${b.key}:${b.count}`).join(",")}:${(c?.recentCases || []).map((r) => `${r.caseId}:${r.status}`).join(",")}:${(c?.stations || []).map((s) => `${s.id}:${s.metric}`).join(",")}`;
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
    wake: (durationMs?: number) => void;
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
    renderer.toneMappingExposure = 1.04;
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

    scene.add(new THREE.HemisphereLight(0xdce8f8, 0x050c18, 0.92));
    const key = new THREE.DirectionalLight(0xf1f5f9, 1.48);
    key.position.set(12, 20, 14);
    scene.add(key);
    const rim = new THREE.DirectionalLight(0x60a5fa, 0.46);
    rim.position.set(-14, 12, -12);
    scene.add(rim);

    const camera = new THREE.PerspectiveCamera(44, vw / vh, 0.2, 110);
    camera.position.set(0, 5.2, 13.2);

    // Ultra-restrained architectural bloom (subtle rim glint only, zero neon halo or washout)
    let composer: EffectComposer | null = null;
    let bloomPass: UnrealBloomPass | null = null;
    try {
      composer = new EffectComposer(renderer);
      composer.addPass(new RenderPass(scene, camera));
      bloomPass = new UnrealBloomPass(new THREE.Vector2(vw, vh), 0.05, 0.14, 0.98);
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

    const isEffectivelyVisible = (obj: THREE.Object3D): boolean => {
      let cur: THREE.Object3D | null = obj;
      while (cur) {
        if (!cur.visible) return false;
        cur = cur.parent;
      }
      return true;
    };

    const hitPickable = (cx: number, cy: number): THREE.Object3D | null => {
      if (!currentRoom || currentRoom.pickables.length === 0) return null;
      const visiblePickables = currentRoom.pickables.filter(isEffectivelyVisible);
      if (visiblePickables.length === 0) return null;
      const rect = renderer.domElement.getBoundingClientRect();
      ndc.x = ((cx - rect.left) / rect.width) * 2 - 1;
      ndc.y = -((cy - rect.top) / rect.height) * 2 + 1;
      raycaster.setFromCamera(ndc, camera);
      const hits = raycaster.intersectObjects(visiblePickables, false);
      return hits.length > 0 ? hits[0].object : null;
    };

    let wakeUntil = performance.now() + 2000;
    let perfRendered = 0;
    let perfSkipped = 0;
    let lastRoomMountMs = 0;
    let lastBuildMs = 0;
    let lastCacheHit = false;
    let perfCacheHits = 0;
    let perfCacheMisses = 0;
    let perfEvictions = 0;
    let perfPreloaded = 0;
    const perfRoomTimings: Array<{
      room: string;
      cacheHit: boolean;
      preloaded: boolean;
      buildMs: number;
      mountMs: number;
      textures: number;
    }> = [];
    const perfHandle = {
      get renderedFrames() { return perfRendered; },
      get skippedFrames() { return perfSkipped; },
      get lastRoomMountMs() { return lastRoomMountMs; },
      get lastBuildMs() { return lastBuildMs; },
      get lastCacheHit() { return lastCacheHit; },
      get cacheHits() { return perfCacheHits; },
      get cacheMisses() { return perfCacheMisses; },
      get evictions() { return perfEvictions; },
      get preloadedCount() { return perfPreloaded; },
      get cachedRoomsCount() { return roomCache.size; },
      get roomTimings() { return perfRoomTimings.slice(); },
      reset() {
        perfRendered = 0;
        perfSkipped = 0;
        perfRoomTimings.length = 0;
      },
    };
    (window as unknown as Record<string, unknown>).__sentinelPerf = perfHandle;

    let disposed = false;
    let lost = false;
    let tabVis = document.visibilityState === "visible";
    let rafId = 0;

    const wake = (durationMs = 1500) => {
      wakeUntil = Math.max(wakeUntil, performance.now() + durationMs);
      if (!rafId && !disposed && !lost && tabVis && !reducedRef.current) {
        rafId = requestAnimationFrame(tick);
      }
    };

    const onDown = (e: PointerEvent) => {
      cancelPreload();
      dragging = true;
      movedDist = 0;
      lx = e.clientX;
      ly = e.clientY;
      wake(1800);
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
        wake(1400);
      } else {
        const obj = hitPickable(e.clientX, e.clientY);
        const hId = (obj?.userData?.pickId as string) || null;
        if (hId !== hoveredId) {
          hoveredId = hId;
          wake(900);
        }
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
          wake(1800);
        }
      }
      dragging = false;
      renderer.domElement.style.cursor = hoveredId ? "pointer" : "grab";
      wake(1200);
    };
    const onWheel = (e: WheelEvent) => {
      if (e.target !== renderer.domElement) return;
      userZoomScale = THREE.MathUtils.clamp(userZoomScale + e.deltaY * 0.00055, 0.55, 1.55);
      wake(1400);
    };

    renderer.domElement.addEventListener("pointerdown", onDown);
    window.addEventListener("pointermove", onMove, { passive: true });
    window.addEventListener("pointerup", onUp);
    renderer.domElement.addEventListener("wheel", onWheel, { passive: true });

    const MAX_CACHED_ROOMS = 12;
    const PRELOAD_NEIGHBORS: Record<FacilityRoomId, FacilityRoomId[]> = {
      command: ["screening", "analytics", "timeline", "forensics"],
      screening: ["forensics", "command"],
      forensics: ["verify", "timeline", "command"],
      verify: ["ledger", "forensics"],
      ledger: ["verify", "analytics"],
      analytics: ["command", "timeline"],
      timeline: ["forensics", "command"],
      settings: ["command"],
    };

    interface CachedRoomEntry {
      id: FacilityRoomId;
      cacheKey: string;
      room: BuiltRoom;
      lastUsedAt: number;
      textureCount: number;
      buildMs: number;
    }

    const roomCache = new Map<string, CachedRoomEntry>();
    let currentEntry: CachedRoomEntry | null = null;
    let pendingMountRaf = 0;
    let pendingMountToken = 0;
    let preloadHandle: number | null = null;
    let preloadUsesIdle = false;

    const sharedMats = new Set<THREE.Material>([
      mats.floorMat,
      mats.titaniumMat,
      mats.obsidianMetalMat,
      mats.brassMat,
      mats.glassWallMat,
    ]);

    const countRoomTextures = (group: THREE.Object3D): number => {
      const texSet = new Set<THREE.Texture>();
      group.traverse((obj) => {
        const m = obj as { material?: THREE.Material | THREE.Material[] };
        if (!m.material) return;
        const arr = Array.isArray(m.material) ? m.material : [m.material];
        for (const mat of arr) {
          if (!sharedMats.has(mat)) {
            const map = (mat as unknown as Record<string, unknown>).map;
            if (map && typeof (map as THREE.Texture).dispose === "function") {
              texSet.add(map as THREE.Texture);
            }
          }
        }
      });
      return texSet.size;
    };

    const disposeRoomEntry = (entry: CachedRoomEntry) => {
      entry.room.dispose?.();
      if (entry.room.group.parent === scene) {
        scene.remove(entry.room.group);
      }
      const geos = new Set<THREE.BufferGeometry>();
      const localMats = new Set<THREE.Material>();
      const localTex = new Set<THREE.Texture>();
      entry.room.group.traverse((obj) => {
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
    };

    const detachCurrentRoom = () => {
      if (!currentEntry) return;
      if (currentEntry.room.group.parent === scene) {
        scene.remove(currentEntry.room.group);
      }
      currentRoom = null;
      currentEntry = null;
    };

    const evictOverflow = (protectedKey: string) => {
      while (roomCache.size > MAX_CACHED_ROOMS) {
        let oldestKey: string | null = null;
        let oldestTs = Infinity;
        for (const [k, v] of roomCache.entries()) {
          if (k === protectedKey || k === currentEntry?.cacheKey) continue;
          if (v.lastUsedAt < oldestTs) {
            oldestTs = v.lastUsedAt;
            oldestKey = k;
          }
        }
        if (!oldestKey) break;
        const victim = roomCache.get(oldestKey);
        roomCache.delete(oldestKey);
        if (victim) {
          disposeRoomEntry(victim);
          perfEvictions += 1;
        }
      }
    };

    const evictStaleVariant = (roomId: FacilityRoomId, keepKey: string) => {
      // Keep at most 1 variant per room ID except timeline (history vs audit share roomId "timeline").
      for (const [k, v] of Array.from(roomCache.entries())) {
        if (v.id !== roomId || k === keepKey || k === currentEntry?.cacheKey) continue;
        if (roomId === "timeline") {
          const keepVariant = keepKey.includes("|tl:audit") ? "audit" : "history";
          const candVariant = k.includes("|tl:audit") ? "audit" : "history";
          if (keepVariant !== candVariant) continue;
        }
        roomCache.delete(k);
        disposeRoomEntry(v);
        perfEvictions += 1;
      }
    };

    const cancelPreload = () => {
      if (preloadHandle === null) return;
      const win = window as unknown as { cancelIdleCallback?: (id: number) => void };
      if (preloadUsesIdle && typeof win.cancelIdleCallback === "function") {
        win.cancelIdleCallback(preloadHandle);
      } else {
        window.clearTimeout(preloadHandle);
      }
      preloadHandle = null;
    };

    const buildAndCacheEntry = (id: FacilityRoomId, cacheKey: string, data: FacilityRoomData): CachedRoomEntry => {
      const tb0 = performance.now();
      const built = buildFacilityRoom(id, mats, data);
      const buildMs = Math.round((performance.now() - tb0) * 100) / 100;
      const textureCount = countRoomTextures(built.group);
      const entry: CachedRoomEntry = {
        id,
        cacheKey,
        room: built,
        lastUsedAt: performance.now(),
        textureCount,
        buildMs,
      };
      roomCache.set(cacheKey, entry);
      evictStaleVariant(id, cacheKey);
      evictOverflow(cacheKey);
      return entry;
    };

    const scheduleIdlePreload = () => {
      cancelPreload();
      if (disposed || lost || !tabVis || dragging || !activeRoomRef.current) return;
      const neighbors = PRELOAD_NEIGHBORS[activeRoomRef.current] || [];
      const targetId = neighbors.find((nid) => {
        if (nid === "forensics" && roomDataRef.current.forensics?.mode === "case") return false;
        const candidateKey = `${nid}|${computeRoomStructKey(nid, roomDataRef.current)}`;
        return !roomCache.has(candidateKey);
      });
      if (!targetId) return;

      const run = () => {
        preloadHandle = null;
        if (disposed || lost || !tabVis || dragging) return;
        const dataSnapshot = roomDataRef.current;
        const preKey = `${targetId}|${computeRoomStructKey(targetId, dataSnapshot)}`;
        if (roomCache.has(preKey)) return;
        const entry = buildAndCacheEntry(targetId, preKey, dataSnapshot);
        perfPreloaded += 1;
        perfRoomTimings.push({
          room: targetId,
          cacheHit: false,
          preloaded: true,
          buildMs: entry.buildMs,
          mountMs: 0,
          textures: entry.textureCount,
        });
        if (perfRoomTimings.length > 40) perfRoomTimings.shift();
        // Chain next idle neighbor quietly after a short breather.
        if (neighbors.some((nid) => !Array.from(roomCache.values()).some((e) => e.id === nid))) {
          scheduleIdlePreload();
        }
      };

      const win = window as unknown as {
        requestIdleCallback?: (cb: () => void, opts?: { timeout: number }) => number;
      };
      if (typeof win.requestIdleCallback === "function") {
        preloadUsesIdle = true;
        preloadHandle = win.requestIdleCallback(run, { timeout: 1800 });
      } else {
        preloadUsesIdle = false;
        preloadHandle = window.setTimeout(run, 900);
      }
    };

    const activateEntry = (entry: CachedRoomEntry, cacheHit: boolean, buildMs: number, tStart: number) => {
      const sameRoom = lastRoomId === entry.id;
      detachCurrentRoom();
      entry.lastUsedAt = performance.now();
      currentEntry = entry;
      currentRoom = entry.room;
      scene.add(entry.room.group);
      goalPos.copy(entry.room.cameraPos);
      goalTarget.copy(entry.room.cameraTarget);
      if (!sameRoom) {
        activeFocusTarget = null;
        activeFocusOffset = null;
        userYawOffset = 0;
        userPitchOffset = 0;
        userZoomScale = 1.0;
        setTooltipRef.current(null);
        lastTipKey = "";
        if (!reducedRef.current) {
          camera.position.set(entry.room.cameraPos.x - 0.8, entry.room.cameraPos.y + 1.4, entry.room.cameraPos.z + 1.6);
        } else {
          camera.position.copy(entry.room.cameraPos);
          curTarget.copy(entry.room.cameraTarget);
        }
        lastRoomId = entry.id;
      }
      renderFrame(clock.getElapsedTime(), !reducedRef.current);
      const mountMs = Math.round((performance.now() - tStart) * 100) / 100;
      lastRoomMountMs = mountMs;
      lastBuildMs = buildMs;
      lastCacheHit = cacheHit;
      if (cacheHit) perfCacheHits += 1;
      else perfCacheMisses += 1;
      perfRoomTimings.push({
        room: entry.id,
        cacheHit,
        preloaded: false,
        buildMs,
        mountMs,
        textures: entry.textureCount,
      });
      if (perfRoomTimings.length > 40) perfRoomTimings.shift();
      wake(sameRoom ? 1100 : 1700);
    };

    let lastRoomId: FacilityRoomId | null = null;
    let isFirstMount = true;
    const mountRoom = (id: FacilityRoomId, data: FacilityRoomData) => {
      const t0 = performance.now();
      cancelPreload();
      if (pendingMountRaf) {
        cancelAnimationFrame(pendingMountRaf);
        pendingMountRaf = 0;
      }
      const token = ++pendingMountToken;
      const cacheKey = `${id}|${computeRoomStructKey(id, data)}`;

      const cached = roomCache.get(cacheKey);
      if (cached) {
        isFirstMount = false;
        if (currentEntry?.cacheKey === cacheKey) {
          lastCacheHit = true;
          lastBuildMs = 0;
          wake(900);
          return;
        }
        activateEntry(cached, true, 0, t0);
        return;
      }

      if (isFirstMount || reducedRef.current) {
        isFirstMount = false;
        const entry = buildAndCacheEntry(id, cacheKey, data);
        activateEntry(entry, false, entry.buildMs, t0);
        return;
      }

      // Cold build on navigation: yield 1 frame so React paints route chrome/HUD immediately without freezing.
      pendingMountRaf = requestAnimationFrame(() => {
        pendingMountRaf = 0;
        if (disposed || lost || token !== pendingMountToken) return;
        const freshCached = roomCache.get(cacheKey);
        if (freshCached) {
          activateEntry(freshCached, true, 0, t0);
          return;
        }
        const entry = buildAndCacheEntry(id, cacheKey, roomDataRef.current);
        activateEntry(entry, false, entry.buildMs, t0);
      });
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
      } else {
        wake(1800);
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
      perfRendered += 1;
    };

    engineRef.current = { mountRoom, applyPreset, wake };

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
      if (reducedRef.current) {
        renderFrame(0, false);
      } else {
        wake(900);
      }
    });
    ro.observe(container);

    const hasContinuousMotion = () =>
      dragging ||
      Boolean(roomDataRef.current.screening?.isProcessing) ||
      roomDataRef.current.verify?.status === "CHECKING";

    function tick() {
      if (disposed || lost || !tabVis || reducedRef.current) {
        rafId = 0;
        return;
      }
      const now = performance.now();
      if (now <= wakeUntil || hasContinuousMotion()) {
        renderFrame(clock.getElapsedTime(), true);
        rafId = requestAnimationFrame(tick);
      } else {
        // Scene is settled: stop hammering EffectComposer + UnrealBloomPass while idle,
        // and opportunistically preload one likely next room in the background.
        perfSkipped += 1;
        rafId = 0;
        scheduleIdlePreload();
      }
    }
    const start = () => {
      wake(1200);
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
      cancelPreload();
      if (pendingMountRaf) cancelAnimationFrame(pendingMountRaf);
      if (rafId) cancelAnimationFrame(rafId);
      ro.disconnect();
      document.removeEventListener("visibilitychange", onVis);
      renderer.domElement.removeEventListener("pointerdown", onDown);
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
      renderer.domElement.removeEventListener("wheel", onWheel);
      renderer.domElement.removeEventListener("webglcontextlost", onLost);
      setTooltipRef.current(null);
      detachCurrentRoom();
      for (const entry of roomCache.values()) {
        disposeRoomEntry(entry);
      }
      roomCache.clear();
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

  useEffect(() => {
    if (!engineRef.current) return;
    engineRef.current.wake(1200);
  }, [selectedItemId, hudMode, roomData]);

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
