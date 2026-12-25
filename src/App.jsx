import React, { useEffect, useRef, useState } from 'react';
import * as d3 from 'd3';
import * as THREE from 'three';

const API_BASE = 'http://127.0.0.1:8000';
const STORAGE_KEY = 'xlibre_25_3_checkpoints_v1';

const PILLARS = [
  {
    id: 'explicit-sync',
    name: 'Explicit Sync',
    maturity: 85,
    status: 'Implemented; hardware-dependent',
    summary: 'DRI3 1.4 and Present 1.4 timeline syncobjs (drmSyncobjEventfd) with PresentPixmapSynced so flips wait on acquire points and signal release points.',
    caveat: 'Tested upstream on AMD Radeon RX 9060 XT (amdgpu); backported to 25.0.0.27, 25.1.12, and 25.2.4. Requires driver validation on older GPUs such as Intel HD Graphics 4000.'
  },
  {
    id: 'xsixel',
    name: 'Xsixel',
    maturity: 75,
    status: 'Implemented; specialized',
    summary: 'Software-framebuffer X server encoding damage-tracked, cell-aligned SIXEL/SIXEL+ patches with nonblocking terminal writes over SSH.',
    caveat: 'Not a GPU-accelerated VDI/RDP replacement; depends on terminal SIXEL/SIXEL+ support and CPU framebuffer encoding.'
  },
  {
    id: 'xnamespace',
    name: 'Xnamespace',
    maturity: 45,
    status: 'Management protocol draft',
    summary: 'Separates X11 clients into logical namespaces with dynamic lifecycle support while leaving the root namespace unrestricted.',
    caveat: 'Not an OS-level sandbox; still requires kernel namespaces, permissions, and privilege boundaries.'
  },
  {
    id: 'xmodesetting',
    name: 'Xmodesetting',
    maturity: 55,
    status: 'Needs hardware validation',
    summary: 'KDrive-based lightweight X server integrating DRM/KMS and optional GLAMOR acceleration.',
    caveat: 'Historical notes flag outstanding rotation and Present page-flip work on target hardware.'
  }
];

const CITATIONS = [
  { label: 'Linuxiac XLibre 25.3 Analysis', url: 'https://linuxiac.com/xlibre-25-3-released-with-explicit-sync-x11-desktops-inside-terminals/' },
  { label: 'XLibre xserver Repository', url: 'https://github.com/X11Libre/xserver' },
  { label: 'proxmox-orchestrator', url: 'https://github.com/swipswaps/proxmox-orchestrator' },
  { label: 'receipts-ocr-rag-v2', url: 'https://github.com/swipswaps/receipts-ocr-rag-v2' }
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
  const [selectedId, setSelectedId] = useState('explicit-sync');
  const [backend, setBackend] = useState({ online: false, vec: false, label: 'probing' });
  const [checkpoints, setCheckpoints] = useState(() => readLocal());
  const [note, setNote] = useState('');
  const [query, setQuery] = useState('');
  const [searchRows, setSearchRows] = useState(null);
  const chartRef = useRef(null);
  const webglRef = useRef(null);

  const selected = PILLARS.find((p) => p.id === selectedId) || PILLARS[0];

  useEffect(() => {
    const el = chartRef.current;
    if (!el) return;
    el.innerHTML = '';
    const svg = d3.select(el).append('svg').attr('width', 540).attr('height', 165);
    svg.selectAll('rect')
      .data(PILLARS)
      .enter()
      .append('rect')
      .attr('x', (_, i) => i * 132 + 12)
      .attr('y', (d) => 132 - d.maturity)
      .attr('width', 100)
      .attr('height', (d) => d.maturity)
      .attr('rx', 4)
      .attr('fill', (d) => (d.id === selectedId ? '#38bdf8' : '#1d4ed8'));
    svg.selectAll('text.lbl')
      .data(PILLARS)
      .enter()
      .append('text')
      .attr('class', 'lbl')
      .attr('x', (_, i) => i * 132 + 12)
      .attr('y', 152)
      .attr('fill', '#cbd5e1')
      .attr('font-size', '11px')
      .text((d) => d.name);
    svg.selectAll('text.val')
      .data(PILLARS)
      .enter()
      .append('text')
      .attr('class', 'val')
      .attr('x', (_, i) => i * 132 + 12)
      .attr('y', (d) => 126 - d.maturity)
      .attr('fill', '#e2e8f0')
      .attr('font-size', '11px')
      .text((d) => `${d.maturity}%`);
  }, [selectedId]);

  useEffect(() => {
    const mount = webglRef.current;
    if (!mount) return;
    mount.innerHTML = '';
    try {
      const scene = new THREE.Scene();
      const camera = new THREE.PerspectiveCamera(45, 2, 0.1, 100);
      camera.position.z = 3.2;
      const renderer = new THREE.WebGLRenderer({ antialias: true });
      renderer.setSize(320, 160);
      mount.appendChild(renderer.domElement);
      const acquireFrame = new THREE.Mesh(
        new THREE.BoxGeometry(1.1, 0.7, 0.25),
        new THREE.MeshBasicMaterial({ color: 0x38bdf8, wireframe: true })
      );
      acquireFrame.position.x = -0.8;
      const scanoutFrame = new THREE.Mesh(
        new THREE.BoxGeometry(1.1, 0.7, 0.25),
        new THREE.MeshBasicMaterial({ color: 0x4ade80, wireframe: true })
      );
      scanoutFrame.position.x = 0.8;
      scene.add(acquireFrame, scanoutFrame);
      renderer.render(scene, camera);
      return () => renderer.dispose();
    } catch {
      mount.textContent = 'WebGL unavailable; D3 & text explainer remain active.';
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
    <main style={{ maxWidth: '980px', margin: '0 auto', padding: '2rem 1.25rem', lineHeight: 1.55 }}>
      <header style={{ borderBottom: '1px solid #1e293b', paddingBottom: '1rem', marginBottom: '1.5rem' }}>
        <h1 style={{ margin: '0 0 0.4rem 0' }}>XLibre 25.3 Explainer</h1>
        <p style={{ margin: 0, color: '#94a3b8' }}>
          Beta pre-release (2026-12-21) | 21 CVEs fixed since 25.2.0 | CTA-861-G HDR metadata groundwork (no HDR output yet) | Backend:{' '}
          <strong style={{ color: backend.online ? '#4ade80' : '#fbbf24' }}>{backend.label}</strong>
          {backend.online ? ` (sqlite-vec: ${backend.vec ? 'on' : 'fallback'})` : ''}
        </p>
      </header>

      <section style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: '1rem', marginBottom: '1.5rem' }}>
        <div style={{ background: '#111827', border: '1px solid #1f2937', borderRadius: '8px', padding: '1rem' }}>
          <h2 style={{ marginTop: 0, fontSize: '1.05rem' }}>How We Got Here</h2>
          <p style={{ margin: 0, color: '#cbd5e1', fontSize: '0.92rem' }}>
            Adapted the dual-plane GitHub Pages + local Docker SQLite WAL/FTS5 architecture from your prior repos. After resolving
            auth, lockfile, Pages <code>build_type=workflow</code> provisioning, and a port-8080 collision, the live site now serves 200 OK.
          </p>
        </div>
        <div style={{ background: '#111827', border: '1px solid #1f2937', borderRadius: '8px', padding: '1rem' }}>
          <h2 style={{ marginTop: 0, fontSize: '1.05rem' }}>Where We Are</h2>
          <p style={{ margin: 0, color: '#cbd5e1', fontSize: '0.92rem' }}>
            Pages deploys automatically on <code>main</code> pushes, while the backend runs at <code>127.0.0.1:8000</code>. XLibre 25.3
            remains experimental—verify driver behavior on Xfce/X11 before replacing a working desktop.
          </p>
        </div>
        <div style={{ background: '#111827', border: '1px solid #1f2937', borderRadius: '8px', padding: '1rem' }}>
          <h2 style={{ marginTop: 0, fontSize: '1.05rem' }}>How to Use</h2>
          <p style={{ margin: 0, color: '#cbd5e1', fontSize: '0.92rem' }}>
            Select a pillar below to inspect maturity and caveats, run <code>docker compose up -d --build</code> for SQLite WAL/FTS5
            persistence, or use the offline <code>localStorage</code> fallback when probing from HTTPS GitHub Pages.
          </p>
        </div>
      </section>

      <section style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem', marginBottom: '1rem' }}>
        {PILLARS.map((p) => (
          <button
            key={p.id}
            type="button"
            onClick={() => setSelectedId(p.id)}
            style={{
              padding: '0.55rem 0.9rem',
              borderRadius: '6px',
              border: '1px solid #334155',
              background: p.id === selectedId ? '#0284c7' : '#111827',
              color: '#f8fafc',
              cursor: 'pointer'
            }}
          >
            {p.name}
          </button>
        ))}
      </section>

      <section style={{ background: '#111827', border: '1px solid #1f2937', borderRadius: '8px', padding: '1rem', marginBottom: '1.5rem' }}>
        <h2 style={{ margin: '0 0 0.35rem 0', fontSize: '1.2rem', color: '#38bdf8' }}>{selected.name}</h2>
        <div style={{ fontSize: '0.85rem', color: '#fbbf24', marginBottom: '0.5rem' }}>{selected.status}</div>
        <p style={{ margin: '0 0 0.5rem 0', color: '#e2e8f0' }}>{selected.summary}</p>
        <p style={{ margin: 0, color: '#94a3b8', fontSize: '0.92rem' }}>Caveat: {selected.caveat}</p>
      </section>

      <section style={{ display: 'flex', flexWrap: 'wrap', gap: '1rem', marginBottom: '1.5rem', alignItems: 'center' }}>
        <div ref={chartRef} />
        <div ref={webglRef} />
      </section>

      <section style={{ background: '#111827', border: '1px solid #1f2937', borderRadius: '8px', padding: '1rem', marginBottom: '1.5rem' }}>
        <h2 style={{ margin: '0 0 0.75rem 0', fontSize: '1.1rem' }}>Validation Checkpoints</h2>
        <form onSubmit={onAdd} style={{ display: 'flex', gap: '0.5rem', marginBottom: '0.5rem' }}>
          <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Add validation checkpoint..." style={{ flex: 1, padding: '0.5rem' }} />
          <button type="submit" style={{ padding: '0.5rem 1rem' }}>Save</button>
        </form>
        <form onSubmit={onSearch} style={{ display: 'flex', gap: '0.5rem', marginBottom: '1rem' }}>
          <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search FTS5 checkpoints..." style={{ flex: 1, padding: '0.5rem' }} />
          <button type="submit" style={{ padding: '0.5rem 1rem' }}>Search</button>
        </form>
        <ul style={{ listStyle: 'none', padding: 0, margin: 0 }}>
          {rows.map((r) => (
            <li key={r.id} style={{ borderTop: '1px solid #1e293b', padding: '0.5rem 0' }}>
              <div>{r.note}</div>
              <small style={{ color: '#64748b' }}>{r.created_at}</small>
            </li>
          ))}
        </ul>
      </section>

      <footer style={{ borderTop: '1px solid #1e293b', paddingTop: '1rem', fontSize: '0.88rem', color: '#94a3b8' }}>
        References:{' '}
        {CITATIONS.map((c, i) => (
          <React.Fragment key={c.url}>
            {i > 0 ? ' | ' : ''}
            <a href={c.url} target="_blank" rel="noreferrer" style={{ color: '#60a5fa' }}>{c.label}</a>
          </React.Fragment>
        ))}
      </footer>
    </main>
  );
}
