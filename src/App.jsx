import React, { useEffect, useRef, useState } from 'react';
import * as d3 from 'd3';
import * as THREE from 'three';

const API_BASE = 'http://127.0.0.1:8000';
const STORAGE_KEY = 'xlibre_25_3_checkpoints_v1';

const PILLARS = [
  { name: 'Explicit Sync', maturity: 85, note: 'DRI3 1.4 / Present 1.4 timeline syncobjs' },
  { name: 'Xsixel', maturity: 75, note: 'Software FB + SIXEL+ over SSH' },
  { name: 'Xnamespace', maturity: 45, note: 'Draft management protocol; not OS sandbox' },
  { name: 'Xmodesetting', maturity: 55, note: 'KDrive DRM/KMS; rotation & flip pending' }
];

function readLocal() {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    return raw ? JSON.parse(raw) : [];
  } catch {
    return [];
  }
}

function writeLocal(items) {
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(items));
  } catch {}
}

export default function App() {
  const [backend, setBackend] = useState({ online: false, vec: false, label: 'probing' });
  const [checkpoints, setCheckpoints] = useState(() => readLocal());
  const [note, setNote] = useState('');
  const [query, setQuery] = useState('');
  const [searchRows, setSearchRows] = useState(null);
  const chartRef = useRef(null);
  const webglRef = useRef(null);

  useEffect(() => {
    const el = chartRef.current;
    if (!el) return;
    el.innerHTML = '';
    const svg = d3.select(el).append('svg').attr('width', 520).attr('height', 140);
    svg.selectAll('rect')
      .data(PILLARS)
      .enter()
      .append('rect')
      .attr('x', (_, i) => i * 128 + 10)
      .attr('y', (d) => 120 - d.maturity)
      .attr('width', 96)
      .attr('height', (d) => d.maturity)
      .attr('fill', '#38bdf8');
    svg.selectAll('text')
      .data(PILLARS)
      .enter()
      .append('text')
      .attr('x', (_, i) => i * 128 + 10)
      .attr('y', 136)
      .attr('fill', '#cbd5e1')
      .attr('font-size', '11px')
      .text((d) => d.name);
  }, []);

  useEffect(() => {
    const mount = webglRef.current;
    if (!mount) return;
    mount.innerHTML = '';
    try {
      const scene = new THREE.Scene();
      const camera = new THREE.PerspectiveCamera(45, 2, 0.1, 100);
      camera.position.z = 3;
      const renderer = new THREE.WebGLRenderer({ antialias: true });
      renderer.setSize(320, 160);
      mount.appendChild(renderer.domElement);
      const mesh = new THREE.Mesh(
        new THREE.BoxGeometry(1.4, 0.8, 0.3),
        new THREE.MeshBasicMaterial({ color: 0x60a5fa, wireframe: true })
      );
      scene.add(mesh);
      renderer.render(scene, camera);
      return () => renderer.dispose();
    } catch {
      mount.textContent = 'WebGL unavailable; running software/D3 fallback.';
    }
  }, []);

  useEffect(() => {
    let alive = true;
    (async () => {
      try {
        const h = await fetch(`${API_BASE}/api/health`);
        if (!h.ok) throw new Error('health');
        const hd = await h.json();
        if (!alive) return;
        setBackend({ online: true, vec: Boolean(hd.vec_available), label: 'docker-backend-detected' });
        const cp = await fetch(`${API_BASE}/api/checkpoints`);
        if (cp.ok) {
          const cd = await cp.json();
          if (alive && Array.isArray(cd.items)) {
            setCheckpoints(cd.items);
            writeLocal(cd.items);
          }
        }
      } catch {
        if (alive) setBackend({ online: false, vec: false, label: 'offline-localStorage' });
      }
    })();
    return () => { alive = false; };
  }, []);

  const onAdd = async (e) => {
    e.preventDefault();
    const text = note.trim();
    if (!text) return;
    const optimistic = { id: Date.now(), note: text, created_at: new Date().toISOString() };
    setCheckpoints((prev) => {
      const next = [optimistic, ...prev];
      writeLocal(next);
      return next;
    });
    setNote('');
    if (backend.online) {
      try {
        const res = await fetch(`${API_BASE}/api/checkpoints`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ note: text })
        });
        if (res.ok) {
          const saved = await res.json();
          setCheckpoints((prev) => {
            const next = [saved, ...prev.filter((x) => x.id !== optimistic.id)];
            writeLocal(next);
            return next;
          });
        }
      } catch {}
    }
  };

  const onSearch = async (e) => {
    e.preventDefault();
    const q = query.trim();
    if (!q) {
      setSearchRows(null);
      return;
    }
    if (backend.online) {
      try {
        const res = await fetch(`${API_BASE}/api/search?q=${encodeURIComponent(q)}`);
        if (res.ok) {
          const data = await res.json();
          setSearchRows(data.items || []);
          return;
        }
      } catch {}
    }
    setSearchRows(checkpoints.filter((c) => c.note.toLowerCase().includes(q.toLowerCase())));
  };

  const rows = searchRows !== null ? searchRows : checkpoints;

  return (
    <main style={{ maxWidth: '960px', margin: '0 auto', padding: '2rem 1rem' }}>
      <h1>XLibre 25.3 Explainer</h1>
      <p style={{ color: '#94a3b8' }}>
        Backend status: <strong style={{ color: backend.online ? '#4ade80' : '#fbbf24' }}>{backend.label}</strong>
        {backend.online ? ` (sqlite-vec: ${backend.vec ? 'on' : 'fallback'})` : ''}
      </p>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '1rem', marginBottom: '1.5rem' }}>
        <div ref={chartRef} />
        <div ref={webglRef} />
      </div>
      <form onSubmit={onAdd} style={{ display: 'flex', gap: '0.5rem', marginBottom: '0.5rem' }}>
        <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Add validation checkpoint..." style={{ flex: 1, padding: '0.5rem' }} />
        <button type="submit" style={{ padding: '0.5rem 1rem' }}>Save</button>
      </form>
      <form onSubmit={onSearch} style={{ display: 'flex', gap: '0.5rem', marginBottom: '1rem' }}>
        <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search FTS5 checkpoints..." style={{ flex: 1, padding: '0.5rem' }} />
        <button type="submit" style={{ padding: '0.5rem 1rem' }}>Search</button>
      </form>
      <ul style={{ listStyle: 'none', padding: 0 }}>
        {rows.map((r) => (
          <li key={r.id} style={{ borderTop: '1px solid #1e293b', padding: '0.5rem 0' }}>
            <div>{r.note}</div>
            <small style={{ color: '#64748b' }}>{r.created_at}</small>
          </li>
        ))}
      </ul>
    </main>
  );
}
