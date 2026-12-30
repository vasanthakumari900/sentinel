"use client";

import type * as THREE from "three";

export const AURELION_PALETTE = {
  void: 0x040812,
  obsidian: 0x070d19,
  navy: 0x101c2c,
  slate: 0x1b2a3c,
  surface: 0x243449,
  cyan: 0x06b6d4,
  cyanBright: 0x22d3ee,
  teal: 0x55d6c2,
  electric: 0x3b82f6,
  electricSoft: 0x60a5fa,
  gold: 0xd6b36a,
  goldSoft: 0xf0d9a3,
  success: 0x22c55e,
  review: 0xfb923c,
  danger: 0xf87171,
} as const;

let cachedWebGLSupport: boolean | null = null;

/**
 * Probes WebGL support once per browser session and immediately releases the probe context
 * so mobile browsers never lose active scene contexts to dangling probe allocations.
 */
export function isWebGLAvailable(): boolean {
  if (typeof window === "undefined" || typeof document === "undefined") {
    return false;
  }
  if (cachedWebGLSupport !== null) {
    return cachedWebGLSupport;
  }
  try {
    const canvas = document.createElement("canvas");
    const gl =
      canvas.getContext("webgl2", { failIfMajorPerformanceCaveat: false }) ||
      canvas.getContext("webgl", { failIfMajorPerformanceCaveat: false }) ||
      canvas.getContext("experimental-webgl", { failIfMajorPerformanceCaveat: false });
    const supported = Boolean(gl);
    if (gl && "getExtension" in gl) {
      try {
        (gl as WebGLRenderingContext).getExtension("WEBGL_lose_context")?.loseContext();
      } catch {}
    }
    cachedWebGLSupport = supported;
    return supported;
  } catch {
    cachedWebGLSupport = false;
    return false;
  }
}

export function getPreferredPower(): WebGLPowerPreference {
  if (typeof window !== "undefined" && window.innerWidth < 768) {
    return "default";
  }
  return "high-performance";
}

export function getSafePixelRatio(): number {
  if (typeof window === "undefined") return 1;
  const isCompact = window.innerWidth < 768;
  const cap = isCompact ? 1.25 : 1.75;
  return Math.min(window.devicePixelRatio || 1, cap);
}

/**
 * Recursively disposes geometries, materials, and attached textures inside a Three.js subtree
 * to prevent GPU memory leaks across React Strict Mode mounts and route transitions.
 */
export function disposeObject3D(root: THREE.Object3D): void {
  const geometries = new Set<THREE.BufferGeometry>();
  const materials = new Set<THREE.Material>();
  const textures = new Set<THREE.Texture>();

  root.traverse((obj) => {
    const candidate = obj as {
      geometry?: THREE.BufferGeometry;
      material?: THREE.Material | THREE.Material[];
    };
    if (candidate.geometry && typeof candidate.geometry.dispose === "function") {
      geometries.add(candidate.geometry);
    }
    if (candidate.material) {
      const list = Array.isArray(candidate.material) ? candidate.material : [candidate.material];
      for (const mat of list) {
        materials.add(mat);
        const rec = mat as unknown as Record<string, unknown>;
        for (const key of [
          "map",
          "alphaMap",
          "aoMap",
          "bumpMap",
          "emissiveMap",
          "metalnessMap",
          "normalMap",
          "roughnessMap",
        ]) {
          const val = rec[key];
          if (val && typeof (val as THREE.Texture).dispose === "function") {
            textures.add(val as THREE.Texture);
          }
        }
        const shaderUniforms = (mat as THREE.ShaderMaterial).uniforms;
        if (shaderUniforms) {
          for (const uniform of Object.values(shaderUniforms)) {
            const val = uniform?.value;
            if (val && typeof (val as THREE.Texture).isTexture === "boolean" && (val as THREE.Texture).isTexture) {
              textures.add(val as THREE.Texture);
            }
          }
        }
      }
    }
  });

  for (const tex of textures) tex.dispose();
  for (const mat of materials) mat.dispose();
  for (const geo of geometries) geo.dispose();
}
