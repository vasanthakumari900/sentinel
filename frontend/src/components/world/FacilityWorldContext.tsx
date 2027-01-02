"use client";

import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import { useAuth } from "@/lib/auth-context";
import { mergeRoomSlice, RoomSliceUpdater } from "@/lib/roomSliceMerge";
import {
  CameraPreset,
  FacilityRoomData,
  FacilityRoomId,
  HoverTooltipPayload,
  HudMode,
  ViewMode,
  resolveRoomFromPath,
} from "./types";

type SelectHandler = (itemId: string) => void;

interface FacilityWorldContextValue {
  activeRoom: FacilityRoomId | null;
  isWorldRoute: boolean;
  roomData: FacilityRoomData;
  setRoomSlice: <K extends keyof FacilityRoomData>(key: K, value: RoomSliceUpdater<FacilityRoomData[K]>) => void;
  selectedItemId: string | null;
  setSelectedItemId: (id: string | null) => void;
  registerSelectHandler: (handler: SelectHandler | null) => void;
  emitSelect: (itemId: string) => void;
  hudMode: HudMode;
  setHudMode: (mode: HudMode) => void;
  cycleHudMode: () => void;
  viewMode: ViewMode;
  setViewMode: (mode: ViewMode) => void;
  toggleViewMode: () => void;
  cameraPreset: CameraPreset;
  cameraPresetNonce: number;
  triggerCameraPreset: (preset: CameraPreset) => void;
  hoverTooltip: HoverTooltipPayload | null;
  setHoverTooltip: (tip: HoverTooltipPayload | null) => void;
  menuOpen: boolean;
  setMenuOpen: (open: boolean) => void;
  hubOpen: boolean;
  setHubOpen: (open: boolean) => void;
  webglFailed: boolean;
  setWebglFailed: (failed: boolean) => void;
  transitionPulse: number;
  navigateToRoom: (href: string) => void;
}

const FacilityWorldContext = createContext<FacilityWorldContextValue | null>(null);

export function FacilityWorldProvider({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { user } = useAuth();

  const activeRoom = useMemo(() => resolveRoomFromPath(pathname), [pathname]);
  const isWorldRoute = Boolean(user && activeRoom);

  const [roomData, setRoomData] = useState<FacilityRoomData>({});
  const [selectedItemId, setSelectedItemId] = useState<string | null>(null);
  const [hudMode, setHudMode] = useState<HudMode>("docked");
  const [viewMode, setViewModeState] = useState<ViewMode>("immersive3d");
  const [cameraPreset, setCameraPreset] = useState<CameraPreset>("overview");
  const [cameraPresetNonce, setCameraPresetNonce] = useState(0);
  const [hoverTooltip, setHoverTooltip] = useState<HoverTooltipPayload | null>(null);
  const [menuOpen, setMenuOpen] = useState(false);
  const [hubOpen, setHubOpen] = useState(false);
  const [webglFailed, setWebglFailed] = useState(false);
  const [transitionPulse, setTransitionPulse] = useState(0);

  // Hydrate persisted Classic 2D / Immersive 3D preference from localStorage
  useEffect(() => {
    try {
      const saved = window.localStorage.getItem("sentinel_view_mode");
      if (saved === "classic2d" || saved === "immersive3d") {
        Promise.resolve().then(() => setViewModeState(saved));
      }
    } catch {
      // Ignore storage access errors in restricted browsing contexts
    }
  }, []);

  // Reset cached per-user 3D room payloads and selections when signing out to prevent cross-session leakage.
  useEffect(() => {
    if (!user) {
      Promise.resolve().then(() => {
        setRoomData({});
        setSelectedItemId(null);
        setHoverTooltip(null);
        setMenuOpen(false);
        setHubOpen(false);
      });
    }
  }, [user]);

  const setViewMode = useCallback((mode: ViewMode) => {
    setViewModeState(mode);
    setHoverTooltip(null);
    try {
      window.localStorage.setItem("sentinel_view_mode", mode);
    } catch {
      // Ignore quota/security errors
    }
  }, []);

  const toggleViewMode = useCallback(() => {
    setViewModeState((prev) => {
      const next: ViewMode = prev === "immersive3d" ? "classic2d" : "immersive3d";
      try {
        window.localStorage.setItem("sentinel_view_mode", next);
      } catch {}
      return next;
    });
    setHoverTooltip(null);
  }, []);

  const triggerCameraPreset = useCallback((preset: CameraPreset) => {
    setCameraPreset(preset);
    setCameraPresetNonce((n) => n + 1);
  }, []);

  const selectHandlerRef = useRef<SelectHandler | null>(null);
  const prevRoomRef = useRef<FacilityRoomId | null>(null);
  const hudModeRef = useRef<HudMode>(hudMode);
  useEffect(() => {
    hudModeRef.current = hudMode;
  }, [hudMode]);

  useEffect(() => {
    if (prevRoomRef.current !== activeRoom) {
      prevRoomRef.current = activeRoom;
      Promise.resolve().then(() => {
        setTransitionPulse((p) => p + 1);
        setSelectedItemId(null);
        setMenuOpen(false);
        if (hudModeRef.current === "immersive") {
          setHudMode("docked");
        }
      });
    }
  }, [activeRoom]);

  useEffect(() => {
    if (!isWorldRoute) return;
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setHubOpen((v) => !v);
      } else if (e.key === "Escape") {
        setHubOpen(false);
        setMenuOpen(false);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [isWorldRoute]);

  const setRoomSlice = useCallback(<K extends keyof FacilityRoomData>(key: K, value: RoomSliceUpdater<FacilityRoomData[K]>) => {
    setRoomData((prev) => ({ ...prev, [key]: mergeRoomSlice(key, prev[key], value) }));
  }, []);

  const registerSelectHandler = useCallback((handler: SelectHandler | null) => {
    selectHandlerRef.current = handler;
  }, []);

  const emitSelect = useCallback((itemId: string) => {
    setSelectedItemId(itemId);
    selectHandlerRef.current?.(itemId);
  }, []);

  const cycleHudMode = useCallback(() => {
    setHudMode((prev) => (prev === "docked" ? "expanded" : prev === "expanded" ? "immersive" : "docked"));
  }, []);

  const navigateToRoom = useCallback(
    (href: string) => {
      setHubOpen(false);
      setMenuOpen(false);
      router.push(href);
    },
    [router]
  );

  const value = useMemo<FacilityWorldContextValue>(
    () => ({
      activeRoom,
      isWorldRoute,
      roomData,
      setRoomSlice,
      selectedItemId,
      setSelectedItemId,
      registerSelectHandler,
      emitSelect,
      hudMode,
      setHudMode,
      cycleHudMode,
      viewMode,
      setViewMode,
      toggleViewMode,
      cameraPreset,
      cameraPresetNonce,
      triggerCameraPreset,
      hoverTooltip,
      setHoverTooltip,
      menuOpen,
      setMenuOpen,
      hubOpen,
      setHubOpen,
      webglFailed,
      setWebglFailed,
      transitionPulse,
      navigateToRoom,
    }),
    [
      activeRoom,
      isWorldRoute,
      roomData,
      setRoomSlice,
      selectedItemId,
      registerSelectHandler,
      emitSelect,
      hudMode,
      cycleHudMode,
      viewMode,
      setViewMode,
      toggleViewMode,
      cameraPreset,
      cameraPresetNonce,
      triggerCameraPreset,
      hoverTooltip,
      menuOpen,
      hubOpen,
      webglFailed,
      transitionPulse,
      navigateToRoom,
    ]
  );

  return <FacilityWorldContext.Provider value={value}>{children}</FacilityWorldContext.Provider>;
}

export function useFacilityWorld(): FacilityWorldContextValue {
  const ctx = useContext(FacilityWorldContext);
  if (!ctx) {
    throw new Error("useFacilityWorld must be used within FacilityWorldProvider");
  }
  return ctx;
}
