import React, { useEffect, useRef, useState } from 'react';
import * as THREE from 'three';

// Loaded lazily, so three.js costs nothing until the Explicit Sync lab opens.
// Ref: https://threejs.org/docs/#api/en/renderers/WebGLRenderer
const COLORS = [0x38bdf8, 0xa78bfa, 0xf472b6];

export default function Buffers3D({ frames, buffers, time }) {
  const mount = useRef(null);
  const view = useRef(null);
  const [error, setError] = useState('');

  useEffect(() => {
    let renderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    } catch (e) {
      setError(e.message);
      return undefined;
    }
    renderer.setSize(320, 150);
    mount.current.appendChild(renderer.domElement);
    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(38, 320 / 150, 0.1, 50);
    camera.position.set(0, 1, 4.6);
    camera.lookAt(0, 0, 0);
    scene.add(new THREE.AmbientLight(0xffffff, 1.4));
    const light = new THREE.DirectionalLight(0xffffff, 2);
    light.position.set(2, 4, 5);
    scene.add(light);
    const geometry = new THREE.BoxGeometry(1.3, 0.85, 0.12);
    const meshes = COLORS.map((color) => new THREE.Mesh(geometry, new THREE.MeshStandardMaterial({ color })));
    meshes.forEach((m) => scene.add(m));
    view.current = { renderer, scene, camera, meshes };
    return () => {
      geometry.dispose();
      meshes.forEach((m) => m.material.dispose());
      renderer.dispose();
      renderer.domElement.remove();
      view.current = null;
    };
  }, []);

  useEffect(() => {
    if (!view.current) return;
    const { renderer, scene, camera, meshes } = view.current;
    meshes.forEach((mesh, b) => {
      mesh.visible = b < buffers;
      const f = frames.filter((x) => x.buffer === b && x.start <= time).pop();
      const scanout = f && time >= f.flip && (f.release === null || time < f.release);
      const x = !f || (f.release !== null && time >= f.release) ? -2.4 : scanout ? 2.4 : time < f.end ? -0.8 : 0.8;
      mesh.position.set(x, (b - 1) * 0.35, -b * 0.4);
      mesh.material.emissive.setHex(f && ((scanout && f.incomplete) || f.overwrite) ? 0xb91c1c : 0);
    });
    renderer.render(scene, camera);
  }, [frames, buffers, time]);

  if (error) return <p className="dim">WebGL unavailable ({error}). The timeline shows the same data.</p>;
  return (
    <figure>
      <div ref={mount} role="img" aria-label="Buffers moving from free to rendering, queued and on screen" />
      <figcaption style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', width: 320, maxWidth: '100%', textAlign: 'center' }}>
        {['free', 'rendering', 'queued', 'on screen'].map((s) => <span key={s}>{s}</span>)}
      </figcaption>
    </figure>
  );
}
