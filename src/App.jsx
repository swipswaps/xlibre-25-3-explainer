import React, { useEffect, useMemo, useRef, useState } from 'react';
import * as d3 from 'd3';
import * as THREE from 'three';

const API_BASE = 'http://127.0.0.1:8000';
const STORAGE_KEY = 'xlibre_25_3_checkpoints_v1';

const PILLARS = [
  { id: 'explicit-sync', name: 'Explicit Sync', maturity: 85 },
  { id: 'xsixel', name: 'Xsixel', maturity: 75 },
  { id: 'xnamespace', name: 'Xnamespace', maturity: 45 },
  { id: 'xmodesetting', name: 'Xmodesetting', maturity: 55 }
];

const SYNC_STAGES = [
  { key: 'submit', label: '1. Submit GPU Frame', desc: 'Client queues rendering commands; timeline acquire point is armed.' },
  { key: 'acquire', label: '2. Wait Acquire Point', desc: 'PresentPixmapSynced defers scanout flip until drmSyncobjEventfd signals.' },
  { key: 'scanout', label: '3. Display Scanout', desc: 'Buffer is locked for display; concurrent client writes are blocked.' },
  { key: 'release', label: '4. Signal Release Point', desc: 'Replacement flip retires prior buffer; client may safely recycle.' }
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
  const [activeLab, setActiveLab] = useState('explicit-sync');
  const [backend, setBackend] = useState({ online: false, vec: false, label: 'probing' });
  const [checkpoints, setCheckpoints] = useState(() => readLocal());
  const [note, setNote] = useState('');
  const [query, setQuery] = useState('');
  const [searchRows, setSearchRows] = useState(null);

  // Explicit Sync lab state
  const [syncMode, setSyncMode] = useState('explicit');
  const [syncStep, setSyncStep] = useState(0);
  const [syncobjReady, setSyncobjReady] = useState(true);

  // Xsixel lab state
  const [sixelPlus, setSixelPlus] = useState(true);
  const [nonblockingIo, setNonblockingIo] = useState(true);
  const [damagePct, setDamagePct] = useState(18);
  const [sshLatencyMs, setSshLatencyMs] = useState(45);

  // Xnamespace lab state
  const [clients, setClients] = useState([
    { id: 'xfce-panel', ns: 'root', role: 'privileged-wm', selection: 'SYS_CLIP_0' },
    { id: 'browser-a', ns: 'ns-work', role: 'client', selection: 'WORK_SEL_1' },
    { id: 'term-b', ns: 'ns-ssh', role: 'client', selection: 'SSH_SEL_2' }
  ]);
  const [selectedClientId, setSelectedClientId] = useState('browser-a');
  const [probeTargetId, setProbeTargetId] = useState('term-b');

  // Xmodesetting lab state
  const [driverStack, setDriverStack] = useState('ivybridge-hd4000');
  const [glamorEnabled, setGlamorEnabled] = useState(true);
  const [rotationDeg, setRotationDeg] = useState(0);

  const chartRef = useRef(null);
  const webglRef = useRef(null);

  useEffect(() => {
    const el = chartRef.current;
    if (!el) return;
    el.innerHTML = '';
    const svg = d3.select(el).append('svg').attr('width', 540).attr('height', 155);
    svg.selectAll('rect')
      .data(PILLARS)
      .enter()
      .append('rect')
      .attr('x', (_, i) => i * 132 + 12)
      .attr('y', (d) => 124 - d.maturity)
      .attr('width', 100)
      .attr('height', (d) => d.maturity)
      .attr('rx', 4)
      .attr('fill', (d) => (d.id === activeLab ? '#38bdf8' : '#1d4ed8'));
    svg.selectAll('text.lbl')
      .data(PILLARS)
      .enter()
      .append('text')
      .attr('class', 'lbl')
      .attr('x', (_, i) => i * 132 + 12)
      .attr('y', 144)
      .attr('fill', '#cbd5e1')
      .attr('font-size', '11px')
      .text((d) => d.name);
    svg.selectAll('text.val')
      .data(PILLARS)
      .enter()
      .append('text')
      .attr('class', 'val')
      .attr('x', (_, i) => i * 132 + 12)
      .attr('y', (d) => 118 - d.maturity)
      .attr('fill', '#e2e8f0')
      .attr('font-size', '11px')
      .text((d) => `${d.maturity}%`);
  }, [activeLab]);

  useEffect(() => {
    const mount = webglRef.current;
    if (!mount) return;
    mount.innerHTML = '';
    try {
      const scene = new THREE.Scene();
      const camera = new THREE.PerspectiveCamera(45, 2, 0.1, 100);
      camera.position.z = 3.2;
      const renderer = new THREE.WebGLRenderer({ antialias: true });
      renderer.setSize(320, 155);
      mount.appendChild(renderer.domElement);
      const bufA = new THREE.Mesh(
        new THREE.BoxGeometry(1.05, 0.7, 0.25),
        new THREE.MeshBasicMaterial({ color: syncStep === 1 || syncStep === 2 ? 0xfbbf24 : 0x38bdf8, wireframe: true })
      );
      bufA.position.x = -0.82;
      const bufB = new THREE.Mesh(
        new THREE.BoxGeometry(1.05, 0.7, 0.25),
        new THREE.MeshBasicMaterial({ color: syncStep === 3 ? 0x4ade80 : 0x64748b, wireframe: true })
      );
      bufB.position.x = 0.82;
      scene.add(bufA, bufB);
      renderer.render(scene, camera);
      return () => renderer.dispose();
    } catch {
      mount.textContent = 'WebGL unavailable; D3 & lab controls remain active.';
    }
  }, [syncStep]);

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

  const syncVerdict = useMemo(() => {
    if (syncMode === 'implicit') {
      return { level: 'warn', text: 'Implicit sync: relies on driver buffer heuristics; race/tearing possible under heavy GPU load.' };
    }
    if (!syncobjReady) {
      return { level: 'warn', text: 'Acquire point unsignalled: PresentPixmapSynced holds flip (prevents scanout of incomplete buffer).' };
    }
    return { level: 'ok', text: 'Explicit sync armed: flip waits for acquire point and signals release point on buffer retirement.' };
  }, [syncMode, syncobjReady]);

  const sixelMetrics = useMemo(() => {
    const rawKb = Math.round((1920 * 1080 * 3 * (damagePct / 100)) / 1024);
    const encodedKb = sixelPlus ? Math.round(rawKb * 0.55) : Math.round(rawKb * 0.92);
    const inputRisk = !nonblockingIo && sshLatencyMs > 60 ? 'BLOCKING INPUT STALL' : 'RESPONSIVE';
    return { rawKb, encodedKb, inputRisk };
  }, [damagePct, sixelPlus, nonblockingIo, sshLatencyMs]);

  const nsVerdict = useMemo(() => {
    const src = clients.find((c) => c.id === selectedClientId) || clients[0];
    const dst = clients.find((c) => c.id === probeTargetId) || clients[1];
    if (src.ns === 'root') {
      return { allowed: true, reason: 'Root namespace remains unrestricted by design (privileged).' };
    }
    if (src.ns === dst.ns) {
      return { allowed: true, reason: `Same logical Xnamespace (${src.ns}); selections/resources share boundary.` };
    }
    return {
      allowed: false,
      reason: `Blocked across Xnamespace boundary (${src.ns} -> ${dst.ns}). Note: draft protocol only; NOT a kernel/PID/mount sandbox.`
    };
  }, [clients, selectedClientId, probeTargetId]);

  const modesettingVerdict = useMemo(() => {
    if (driverStack === 'amdgpu-rx9060') {
      return 'Primary test profile matches upstream notes; validate KDrive rotation/page-flip separately.';
    }
    if (rotationDeg !== 0) {
      return `Caution: ${rotationDeg} deg rotation + KDrive Xmodesetting needs hardware validation (historical flip/rotation caveats).`;
    }
    return `Intel HD 4000 (Ivy Bridge): keep current X11/Xfce baseline unless testing drmSyncobjEventfd + GLAMOR=${glamorEnabled} in a disposable VT.`;
  }, [driverStack, rotationDeg, glamorEnabled]);

  const updateClientNs = (id, ns) => {
    setClients((prev) => prev.map((c) => (c.id === id ? { ...c, ns } : c)));
  };

  const saveLabCheckpoint = async (text) => {
    const clean = text.trim();
    if (!clean) return;
    const optimistic = { id: Date.now(), note: clean, created_at: new Date().toISOString() };
    setCheckpoints((prev) => {
      const next = [optimistic, ...prev];
      writeLocal(next);
      return next;
    });
    if (backend.online) {
      try {
        const res = await fetch(`${API_BASE}/api/checkpoints`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ note: clean })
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

  const onAdd = async (e) => {
    e.preventDefault();
    await saveLabCheckpoint(note);
    setNote('');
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
    <main style={{ maxWidth: '1020px', margin: '0 auto', padding: '2rem 1.25rem', lineHeight: 1.55 }}>
      <header style={{ borderBottom: '1px solid #1e293b', paddingBottom: '1rem', marginBottom: '1.25rem' }}>
        <h1 style={{ margin: '0 0 0.35rem 0' }}>XLibre 25.3 Interactive Explainer Lab</h1>
        <p style={{ margin: 0, color: '#94a3b8', fontSize: '0.92rem' }}>
          Beta 25.3.0 (2026-12-21) | 21 CVEs fixed since 25.2.0 | CTA-861-G EDID metadata only | Backend:{' '}
          <strong style={{ color: backend.online ? '#4ade80' : '#fbbf24' }}>{backend.label}</strong>
          {backend.online ? ` (sqlite-vec: ${backend.vec ? 'on' : 'fallback'})` : ''}
        </p>
      </header>

      <section style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: '0.85rem', marginBottom: '1.25rem' }}>
        <div style={{ background: '#111827', border: '1px solid #1f2937', borderRadius: '8px', padding: '0.9rem' }}>
          <h2 style={{ margin: '0 0 0.3rem 0', fontSize: '1rem' }}>How We Got Here</h2>
          <p style={{ margin: 0, color: '#cbd5e1', fontSize: '0.88rem' }}>
            Built on your dual-plane GitHub Pages + local Docker SQLite WAL/FTS5 repos; resolved gh auth, lockfile, Pages workflow provisioning, and port-8080 collision.
          </p>
        </div>
        <div style={{ background: '#111827', border: '1px solid #1f2937', borderRadius: '8px', padding: '0.9rem' }}>
          <h2 style={{ margin: '0 0 0.3rem 0', fontSize: '1rem' }}>Where We Are</h2>
          <p style={{ margin: 0, color: '#cbd5e1', fontSize: '0.88rem' }}>
            Pages deploys automatically from <code>main</code>; Docker backend is healthy at <code>127.0.0.1:8000</code>. XLibre 25.3 remains experimental pre-release.
          </p>
        </div>
        <div style={{ background: '#111827', border: '1px solid #1f2937', borderRadius: '8px', padding: '0.9rem' }}>
          <h2 style={{ margin: '0 0 0.3rem 0', fontSize: '1rem' }}>How to Use</h2>
          <p style={{ margin: 0, color: '#cbd5e1', fontSize: '0.88rem' }}>
            Switch labs below to test flip gating, SIXEL+ backpressure, namespace isolation, and KDrive DRM/KMS caveats, then log findings to SQLite WAL.
          </p>
        </div>
      </section>

      <nav style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem', marginBottom: '1rem' }}>
        {PILLARS.map((p) => (
          <button
            key={p.id}
            type="button"
            onClick={() => setActiveLab(p.id)}
            style={{
              padding: '0.55rem 0.95rem',
              borderRadius: '6px',
              border: '1px solid #334155',
              background: activeLab === p.id ? '#0284c7' : '#111827',
              color: '#f8fafc',
              cursor: 'pointer',
              fontWeight: activeLab === p.id ? 600 : 400
            }}
          >
            {p.name} Lab
          </button>
        ))}
      </nav>

      {activeLab === 'explicit-sync' && (
        <section style={{ background: '#111827', border: '1px solid #1f2937', borderRadius: '8px', padding: '1rem', marginBottom: '1.25rem' }}>
          <h2 style={{ margin: '0 0 0.5rem 0', color: '#38bdf8' }}>Explicit Sync Lab (DRI3 1.4 / Present 1.4)</h2>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.75rem', marginBottom: '0.75rem' }}>
            <label><input type="radio" checked={syncMode === 'explicit'} onChange={() => setSyncMode('explicit')} /> PresentPixmapSynced (explicit)</label>
            <label><input type="radio" checked={syncMode === 'implicit'} onChange={() => setSyncMode('implicit')} /> Legacy implicit fence</label>
            <label><input type="checkbox" checked={syncobjReady} onChange={(e) => setSyncobjReady(e.target.checked)} /> Acquire point signalled</label>
          </div>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.4rem', marginBottom: '0.75rem' }}>
            {SYNC_STAGES.map((s, idx) => (
              <button
                key={s.key}
                type="button"
                onClick={() => setSyncStep(idx)}
                style={{ padding: '0.4rem 0.7rem', borderRadius: '5px', border: '1px solid #334155', background: syncStep === idx ? '#1e3a8a' : '#0f172a', color: '#e2e8f0', cursor: 'pointer' }}
              >
                {s.label}
              </button>
            ))}
          </div>
          <p style={{ margin: '0 0 0.4rem 0', color: '#e2e8f0' }}>{SYNC_STAGES[syncStep].desc}</p>
          <p style={{ margin: '0 0 0.75rem 0', color: syncVerdict.level === 'ok' ? '#4ade80' : '#fbbf24' }}>{syncVerdict.text}</p>
          <button type="button" onClick={() => saveLabCheckpoint(`[Explicit Sync] mode=${syncMode} step=${SYNC_STAGES[syncStep].key} ready=${syncobjReady}`)}>
            Log Sync State to Checkpoints
          </button>
        </section>
      )}

      {activeLab === 'xsixel' && (
        <section style={{ background: '#111827', border: '1px solid #1f2937', borderRadius: '8px', padding: '1rem', marginBottom: '1.25rem' }}>
          <h2 style={{ margin: '0 0 0.5rem 0', color: '#38bdf8' }}>Xsixel Transport & Backpressure Lab</h2>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '1rem', marginBottom: '0.75rem' }}>
            <label><input type="checkbox" checked={sixelPlus} onChange={(e) => setSixelPlus(e.target.checked)} /> SIXEL+ (RGB24 / adaptive pacing)</label>
            <label><input type="checkbox" checked={nonblockingIo} onChange={(e) => setNonblockingIo(e.target.checked)} /> Nonblocking terminal writes</label>
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))', gap: '0.75rem', marginBottom: '0.75rem' }}>
            <label>
              Damage region: {damagePct}%
              <input type="range" min="1" max="100" value={damagePct} onChange={(e) => setDamagePct(Number(e.target.value))} style={{ width: '100%' }} />
            </label>
            <label>
              SSH/Tailscale RTT: {sshLatencyMs} ms
              <input type="range" min="5" max="250" value={sshLatencyMs} onChange={(e) => setSshLatencyMs(Number(e.target.value))} style={{ width: '100%' }} />
            </label>
          </div>
          <p style={{ margin: '0 0 0.75rem 0', color: '#cbd5e1' }}>
            Raw FB delta: <strong>{sixelMetrics.rawKb} KB</strong> | Encoded patch: <strong>{sixelMetrics.encodedKb} KB</strong> | Input health:{' '}
            <strong style={{ color: sixelMetrics.inputRisk === 'RESPONSIVE' ? '#4ade80' : '#f87171' }}>{sixelMetrics.inputRisk}</strong>
          </p>
          <button type="button" onClick={() => saveLabCheckpoint(`[Xsixel] plus=${sixelPlus} nonblock=${nonblockingIo} dmg=${damagePct}% rtt=${sshLatencyMs}ms`)}>
            Log Xsixel Profile to Checkpoints
          </button>
        </section>
      )}

      {activeLab === 'xnamespace' && (
        <section style={{ background: '#111827', border: '1px solid #1f2937', borderRadius: '8px', padding: '1rem', marginBottom: '1.25rem' }}>
          <h2 style={{ margin: '0 0 0.5rem 0', color: '#38bdf8' }}>Xnamespace Boundary Simulator (Draft Protocol)</h2>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '0.6rem', marginBottom: '0.75rem' }}>
            {clients.map((c) => (
              <div key={c.id} style={{ background: '#0f172a', border: '1px solid #334155', borderRadius: '6px', padding: '0.65rem' }}>
                <strong>{c.id}</strong> <span style={{ color: '#94a3b8', fontSize: '0.82rem' }}>({c.role})</span>
                <div style={{ marginTop: '0.35rem' }}>
                  <select value={c.ns} onChange={(e) => updateClientNs(c.id, e.target.value)} style={{ width: '100%', padding: '0.3rem' }}>
                    <option value="root">root (unrestricted)</option>
                    <option value="ns-work">ns-work</option>
                    <option value="ns-ssh">ns-ssh</option>
                  </select>
                </div>
              </div>
            ))}
          </div>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.75rem', alignItems: 'center', marginBottom: '0.65rem' }}>
            <label>
              Probe from:{' '}
              <select value={selectedClientId} onChange={(e) => setSelectedClientId(e.target.value)}>
                {clients.map((c) => <option key={c.id} value={c.id}>{c.id}</option>)}
              </select>
            </label>
            <label>
              Target:{' '}
              <select value={probeTargetId} onChange={(e) => setProbeTargetId(e.target.value)}>
                {clients.map((c) => <option key={c.id} value={c.id}>{c.id}</option>)}
              </select>
            </label>
          </div>
          <p style={{ margin: '0 0 0.75rem 0', color: nsVerdict.allowed ? '#fbbf24' : '#4ade80' }}>{nsVerdict.reason}</p>
          <button type="button" onClick={() => saveLabCheckpoint(`[Xnamespace] ${selectedClientId}->${probeTargetId} allowed=${nsVerdict.allowed}`)}>
            Log Namespace Probe to Checkpoints
          </button>
        </section>
      )}

      {activeLab === 'xmodesetting' && (
        <section style={{ background: '#111827', border: '1px solid #1f2937', borderRadius: '8px', padding: '1rem', marginBottom: '1.25rem' }}>
          <h2 style={{ margin: '0 0 0.5rem 0', color: '#38bdf8' }}>Xmodesetting Readiness Matrix (KDrive DRM/KMS)</h2>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '1rem', alignItems: 'center', marginBottom: '0.75rem' }}>
            <label>
              Target stack:{' '}
              <select value={driverStack} onChange={(e) => setDriverStack(e.target.value)}>
                <option value="ivybridge-hd4000">Intel HD 4000 (Ivy Bridge / Xfce X11)</option>
                <option value="amdgpu-rx9060">AMD Radeon RX 9060 XT (amdgpu)</option>
              </select>
            </label>
            <label>
              Rotation:{' '}
              <select value={rotationDeg} onChange={(e) => setRotationDeg(Number(e.target.value))}>
                <option value={0}>0 deg</option>
                <option value={90}>90 deg</option>
                <option value={270}>270 deg</option>
              </select>
            </label>
            <label><input type="checkbox" checked={glamorEnabled} onChange={(e) => setGlamorEnabled(e.target.checked)} /> GLAMOR enabled</label>
          </div>
          <p style={{ margin: '0 0 0.75rem 0', color: '#cbd5e1' }}>{modesettingVerdict}</p>
          <button type="button" onClick={() => saveLabCheckpoint(`[Xmodesetting] stack=${driverStack} rot=${rotationDeg} glamor=${glamorEnabled}`)}>
            Log Modesetting Check to Checkpoints
          </button>
        </section>
      )}

      <section style={{ display: 'flex', flexWrap: 'wrap', gap: '1rem', marginBottom: '1.25rem', alignItems: 'center' }}>
        <div ref={chartRef} />
        <div ref={webglRef} />
      </section>

      <section style={{ background: '#111827', border: '1px solid #1f2937', borderRadius: '8px', padding: '1rem', marginBottom: '1.25rem' }}>
        <h2 style={{ margin: '0 0 0.65rem 0', fontSize: '1.1rem' }}>Validation Checkpoints (SQLite WAL/FTS5 + localStorage)</h2>
        <form onSubmit={onAdd} style={{ display: 'flex', gap: '0.5rem', marginBottom: '0.5rem' }}>
          <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Add validation checkpoint..." style={{ flex: 1, padding: '0.5rem' }} />
          <button type="submit" style={{ padding: '0.5rem 1rem' }}>Save</button>
        </form>
        <form onSubmit={onSearch} style={{ display: 'flex', gap: '0.5rem', marginBottom: '0.9rem' }}>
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

      <footer style={{ borderTop: '1px solid #1e293b', paddingTop: '0.9rem', fontSize: '0.88rem', color: '#94a3b8' }}>
        References:{' '}
        <a href="https://linuxiac.com/xlibre-25-3-released-with-explicit-sync-x11-desktops-inside-terminals/" target="_blank" rel="noreferrer" style={{ color: '#60a5fa' }}>Linuxiac XLibre 25.3</a>
        {' | '}
        <a href="https://github.com/X11Libre/xserver" target="_blank" rel="noreferrer" style={{ color: '#60a5fa' }}>XLibre xserver</a>
        {' | '}
        <a href="https://github.com/swipswaps/proxmox-orchestrator" target="_blank" rel="noreferrer" style={{ color: '#60a5fa' }}>proxmox-orchestrator</a>
      </footer>
    </main>
  );
}
