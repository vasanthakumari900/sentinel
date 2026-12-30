"use client";

import * as THREE from "three";

/**
 * Generates a lightweight procedural studio environment map using PMREMGenerator.
 * Gives metallic titanium bevels, champagne-gold EMV contacts, and clearcoat layers
 * crisp curved specular reflections without external HDR files or CSP changes.
 */
export function createStudioEnvironment(renderer: THREE.WebGLRenderer): THREE.WebGLRenderTarget {
  const pmrem = new THREE.PMREMGenerator(renderer);
  pmrem.compileEquirectangularShader();

  const envScene = new THREE.Scene();
  envScene.background = new THREE.Color(0x060c18);

  const panelGeo = new THREE.PlaneGeometry(1, 1);

  const addSoftbox = (
    color: number,
    intensity: number,
    pos: [number, number, number],
    scale: [number, number]
  ) => {
    const mat = new THREE.MeshBasicMaterial({
      color: new THREE.Color(color).multiplyScalar(intensity),
      side: THREE.DoubleSide,
    });
    const mesh = new THREE.Mesh(panelGeo, mat);
    mesh.position.set(pos[0], pos[1], pos[2]);
    mesh.scale.set(scale[0], scale[1], 1);
    mesh.lookAt(0, 0, 0);
    envScene.add(mesh);
  };

  // Overhead cool key softbox
  addSoftbox(0xdbeafe, 2.2, [0, 6.5, 4.0], [10, 4.5]);
  // Strong left cyan edge reflection strip
  addSoftbox(0x22d3ee, 2.6, [-7.5, 2.0, 3.2], [4.5, 8.5]);
  // Right electric-blue vertical kicker
  addSoftbox(0x60a5fa, 2.0, [7.8, -0.5, 2.5], [4.2, 7.5]);
  // Warm champagne-gold accent strip for authentic metallic warmth
  addSoftbox(0xf0d9a3, 2.4, [3.2, 5.2, -5.0], [6.5, 3.2]);
  // Subtle lower cool bounce so dark undersides never crush to pure black
  addSoftbox(0x1e3a5f, 1.35, [0, -6.0, 2.0], [12, 5]);

  const rt = pmrem.fromScene(envScene, 0.04);

  // Dispose temporary scene resources immediately
  envScene.traverse((obj) => {
    const m = obj as THREE.Mesh;
    if (m.material && typeof (m.material as THREE.Material).dispose === "function") {
      (m.material as THREE.Material).dispose();
    }
  });
  panelGeo.dispose();
  pmrem.dispose();

  return rt;
}

/**
 * Generates a smooth radial atmospheric glow texture for depth planes behind 3D hero/monolith elements.
 */
export function createBackdropGlowTexture(
  primaryRgba: string,
  secondaryRgba: string,
  goldRgba = "rgba(214, 179, 106, 0.08)"
): THREE.CanvasTexture {
  const size = 512;
  const canvas = document.createElement("canvas");
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext("2d");
  if (!ctx) {
    return new THREE.CanvasTexture(canvas);
  }

  ctx.clearRect(0, 0, size, size);

  const g1 = ctx.createRadialGradient(size * 0.42, size * 0.46, 12, size * 0.42, size * 0.46, size * 0.46);
  g1.addColorStop(0, primaryRgba);
  g1.addColorStop(0.48, secondaryRgba);
  g1.addColorStop(1, "rgba(4, 8, 18, 0)");
  ctx.fillStyle = g1;
  ctx.fillRect(0, 0, size, size);

  const g2 = ctx.createRadialGradient(size * 0.68, size * 0.34, 8, size * 0.68, size * 0.34, size * 0.3);
  g2.addColorStop(0, goldRgba);
  g2.addColorStop(1, "rgba(4, 8, 18, 0)");
  ctx.fillStyle = g2;
  ctx.fillRect(0, 0, size, size);

  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.needsUpdate = true;
  return texture;
}
