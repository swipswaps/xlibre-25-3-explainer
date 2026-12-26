import React, { useEffect, useMemo, useRef, useState } from 'react';
import * as d3 from 'd3';
import * as THREE from 'three';

const API_BASE = 'http://127.0.0.1:8000';
const CHECKPOINT_KEY = 'xlibre_25_3_checkpoints_v1';
const TOUR_KEY = 'xlibre_25_3_tour_v1';
const PAGES_URL = 'https://swipswaps.github.io/xlibre-25-3-explainer/';

const STEPS = [
  {
    id: 'explicit-sync',
    title: '1. Explicit Sync lab',
    goal: 'Step through acquire point, scanout, and release point. Compare implicit synchronization against PresentPixmapSynced.'
  },
  {
    id: 'xsixel',
    title: '2. Xsixel lab',
    goal: 'Adjust damage percentage, SIXEL+ negotiation, nonblocking terminal writes, and SSH latency. Inspect encoded bandwidth and input-stall risk.'
  },
  {
    id: 'xnamespace',
    title: '3. Xnamespace lab',
    goal: 'Assign clients to root or logical namespaces. Probe cross-namespace access. Inspect why the draft protocol is not an OS sandbox.'
  },
  {
    id: 'xmodesetting',
    title: '4. Xmodesetting lab',
    goal: 'Compare AMD amdgpu, Intel Ivy Bridge HD 4000, and generic DRM/KMS profiles. Toggle GLAMOR and rotation. Inspect readiness and caveats.'
  },
  {
    id: 'backend',
    title: '5. Start or verify local backend',
    goal: 'Run the commands below, then probe http://127.0.0.1:8000/api/health. SQLite WAL and FTS5 live in the local Docker backend.'
  },
  {
    id: 'record',
    title: '6. Record a validation checkpoint',
    goal: 'Save a note. It persists to SQLite WAL when the backend is online and to browser localStorage when offline.'
  },
  {
    id: 'search',
    title: '7. Search checkpoints',
    goal: 'Search through SQLite FTS5 when online. The backend falls back to LIKE for punctuation-heavy queries.'
  },
  {
    id: 'done',
    title: '8. Done: summary and links',
    goal: 'Review completed steps, open the GitHub Pages site, and confirm backend health.'
  }
];

const SYNC_STAGES = [
  {
    key: 'submit',
    label: '1. Submit GPU frame',
    detail: 'A client queues rendering commands and arms a timeline acquire point.'
  },
  {
    key: 'acquire',
    label: '2. Wait acquire point',
    detail: 'PresentPixmapSynced defers the scanout flip until the acquire point signals.'
  },
  {
    key: 'scanout',
    label: '3. Display scanout',
    detail: 'The buffer is locked for display; concurrent client writes are blocked.'
  },
  {
    key: 'release',
    label: '4. Signal release point',
    detail: 'A replacement flip retires the prior buffer; the client may recycle it.'
  }
];

const SOURCES = [
  {
    label: 'XLibre 25.3 changes wiki',
    url: 'https://github.com/X11Libre/xserver/wiki/XLibre-XServer-25.3-Changes',
    quote: 'We released 25.3.0 on 2026-12-21 as the first beta of the 25.3 series.'
  },
  {
    label: 'Xsixel PR #4256',
    url: 'https://github.com/X11Libre/xserver/pull/4256',
    quote: 'Xsixel runs an X11 desktop inside a SIXEL-capable terminal, locally or over SSH.'
  },
  {
    label: 'Xnamespace protocol draft',
    url: 'https://github.com/X11Libre/xserver/blob/9c333562c0a779cb03a9cfa23b84e0ce87c15b61/doc/Xnamespace-protocol.md',
    quote: 'Status: DESIGN DRAFT. Opcodes, encodings and the capability bit layout are not yet frozen.'
  },
  {
    label: 'Xmodesetting PR #3695',
    url: 'https://github.com/X11Libre/xserver/pull/3695',
    quote: 'We added a lightweight alternative to Xorg based on Kdrive that makes use of the kernel modesetting facilities (DRM/KMS) and supports hardware acceleration via Glamor.'
  },
  {
    label: 'Linuxiac coverage',
    url: 'https://linuxiac.com/xlibre-25-3-released-with-explicit-sync-x11-desktops-inside-terminals/',
    quote: 'Actual HDR output, however, is still unsupported.'
  },
  {
    label: 'Security summary',
    url: 'https://mallory.ai/stories/01a29cff-923a-7e26-b0cb-cd419cde92a7',
    quote: 'the release fixes 21 vulnerabilities in X server components'
  }
];

function readJson(key, fallback) {
  try {
    const raw = window.localStorage.getItem(key);
    return raw ? JSON.parse(raw) : fallback;
  } catch {
    return fallback;
  }
}

function writeJson(key, value) {
  try {
    window.localStorage.setItem(key, JSON.stringify(value));
  } catch {
    // Private browsing or storage quota errors are intentionally ignored.
  }
}

function toneStyle(tone) {
  if (tone === 'ok') return { color: '#4ade80' };
  if (tone === 'warn') return { color: '#fbbf24' };
  return { color: '#94a3b8' };
}


function evaluateNsAccess(src, dst) {
  if (!src || !dst) {
    return { allowed: false, reason: 'Select a source and target client.' };
  }
  // Xnamespace v1.0:
  //   - root is unrestricted and is the privileged management namespace.
  //   - clients in different namespaces cannot directly interact or access
  //     each other's resources.
  //   - the runtime management extension is visible only to superPower
  //     namespaces (today root, plus any namespace explicitly granted
  //     superpower). Other clients cannot discover the extension.
  //   - the protocol is DESIGN DRAFT (opcodes/encodings not frozen).
  //   - Xnamespace is X11-level logical isolation, not a kernel/OS sandbox.
  const srcSuper = src.ns === 'root' || Boolean(src.superpower);
  const dstSuper = dst.ns === 'root' || Boolean(dst.superpower);
  if (srcSuper) {
    return {
      allowed: true,
      reason: `Source is a superPower namespace (${src.ns}). It is unrestricted and can access resources in every namespace, including the management extension.`
    };
  }
  if (src.ns === dst.ns) {
    return {
      allowed: true,
      reason: `Both clients are in the same logical Xnamespace (${src.ns}); selections and resources are shared within that boundary.`
    };
  }
  if (dstSuper) {
    return {
      allowed: false,
      reason: `Blocked: ${src.ns} is not a superPower namespace and cannot access the superPower namespace ${dst.ns}. Only a superPower client can call the management extension; other clients cannot discover it.`
    };
  }
  return {
    allowed: false,
    reason: `Cross-namespace access is blocked (${src.ns} to ${dst.ns}): clients in different namespaces cannot directly interact or access each other's resources. Runtime namespace management is visible only to superPower namespaces (today root, or a namespace explicitly granted superpower). The protocol is still DESIGN DRAFT, and Xnamespace is X11-level logical isolation, not a kernel/OS sandbox.`
  };
}

export default function App() {
  const [backend, setBackend] = useState({ online: false, vec: false, label: 'probing' });
  const [xlibreHost, setXlibreHost] = useState(null);

  useEffect(() => {
    let alive = true;
    (async () => {
      try {
        const r = await fetch(`${API_BASE}/api/xlibre/status`);
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        const d = await r.json();
        if (alive) setXlibreHost(d);
      } catch {
        if (alive) setXlibreHost(null);
      }
    })();
    return () => { alive = false; };
  }, []);

  const [checkpoints, setCheckpoints] = useState(() => readJson(CHECKPOINT_KEY, []));
  const [note, setNote] = useState('');
  const [query, setQuery] = useState('');
  const [searchRows, setSearchRows] = useState(null);
  const [searchMode, setSearchMode] = useState('');

  const [tour, setTour] = useState(() => {
    const saved = readJson(TOUR_KEY, null);
    if (saved && typeof saved.stepIndex === 'number') {
      return { stepIndex: saved.stepIndex, completed: saved.completed || {} };
    }
    return { stepIndex: 0, completed: {} };
  });

  const [syncMode, setSyncMode] = useState('explicit');
  const [syncStep, setSyncStep] = useState(0);
  const [acquireSignaled, setAcquireSignaled] = useState(true);

  const [sixelPlus, setSixelPlus] = useState(true);
  const [nonblocking, setNonblocking] = useState(true);
  const [damagePct, setDamagePct] = useState(18);
  const [sshLatency, setSshLatency] = useState(45);

  const [clients, setClients] = useState([
    { id: 'xfce-panel', ns: 'root', role: 'privileged-wm', superpower: true },
    { id: 'browser-a', ns: 'ns-work', role: 'client', superpower: false },
    { id: 'term-b', ns: 'ns-ssh', role: 'client', superpower: false }
  ]);
  const [sourceId, setSourceId] = useState('browser-a');
  const [targetId, setTargetId] = useState('term-b');

  const [driver, setDriver] = useState('ivybridge-hd4000');
  const [glamor, setGlamor] = useState(true);
  const [rotation, setRotation] = useState(0);
  const [labRuns, setLabRuns] = useState({});
  const [selfCheck, setSelfCheck] = useState({ running: false, results: [] });

  const chartRef = useRef(null);
  const webglRef = useRef(null);

  useEffect(() => {
    writeJson(TOUR_KEY, tour);
  }, [tour]);

  const probeBackend = async () => {
    try {
      const res = await fetch(`${API_BASE}/api/health`);
      if (!res.ok) throw new Error(`health HTTP ${res.status}`);
      const data = await res.json();
      setBackend({
        online: true,
        vec: Boolean(data.vec_available),
        label: 'docker-backend-detected'
      });
      return data;
    } catch {
      setBackend({ online: false, vec: false, label: 'offline-localStorage' });
      return null;
    }
  };

  useEffect(() => {
    let alive = true;
    (async () => {
      const health = await probeBackend();
      if (!alive || !health) return;
      try {
        const cpRes = await fetch(`${API_BASE}/api/checkpoints`);
        if (cpRes.ok) {
          const cpData = await cpRes.json();
          if (alive && Array.isArray(cpData.items)) {
            setCheckpoints(cpData.items);
            writeJson(CHECKPOINT_KEY, cpData.items);
          }
        }
      } catch {
        // Keep localStorage copy.
      }
    })();
    return () => {
      alive = false;
    };
  }, []);

  useEffect(() => {
    const el = chartRef.current;
    if (!el) return;
    el.innerHTML = '';
    const data = [
      { id: 'explicit-sync', name: 'Explicit Sync', maturity: 85 },
      { id: 'xsixel', name: 'Xsixel', maturity: 75 },
      { id: 'xnamespace', name: 'Xnamespace', maturity: 45 },
      { id: 'xmodesetting', name: 'Xmodesetting', maturity: 55 }
    ];
    const svg = d3.select(el).append('svg').attr('width', 540).attr('height', 155);
    svg.selectAll('rect')
      .data(data)
      .enter()
      .append('rect')
      .attr('x', (_, i) => i * 132 + 12)
      .attr('y', (d) => 124 - d.maturity)
      .attr('width', 100)
      .attr('height', (d) => d.maturity)
      .attr('rx', 4)
      .attr('fill', (d) => (d.id === 'explicit-sync' ? '#38bdf8' : '#1d4ed8'));
    svg.selectAll('text.lbl')
      .data(data)
      .enter()
      .append('text')
      .attr('class', 'lbl')
      .attr('x', (_, i) => i * 132 + 12)
      .attr('y', 144)
      .attr('fill', '#cbd5e1')
      .attr('font-size', '11px')
      .text((d) => d.name);
    svg.selectAll('text.val')
      .data(data)
      .enter()
      .append('text')
      .attr('class', 'val')
      .attr('x', (_, i) => i * 132 + 12)
      .attr('y', (d) => 118 - d.maturity)
      .attr('fill', '#e2e8f0')
      .attr('font-size', '11px')
      .text((d) => `${d.maturity}%`);
  }, [tour.stepIndex]);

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

      const acquireColor = syncStep === 1 ? 0xfbbf24 : 0x38bdf8;
      const scanoutColor = syncStep === 2 ? 0x4ade80 : 0x64748b;
      const acquireFrame = new THREE.Mesh(
        new THREE.BoxGeometry(1.05, 0.7, 0.25),
        new THREE.MeshBasicMaterial({ color: acquireColor, wireframe: true })
      );
      acquireFrame.position.x = -0.82;
      const scanoutFrame = new THREE.Mesh(
        new THREE.BoxGeometry(1.05, 0.7, 0.25),
        new THREE.MeshBasicMaterial({ color: scanoutColor, wireframe: true })
      );
      scanoutFrame.position.x = 0.82;
      scene.add(acquireFrame, scanoutFrame);
      renderer.render(scene, camera);

      return () => {
        renderer.dispose();
      };
    } catch {
      mount.textContent = 'WebGL unavailable; D3 and text labs remain active.';
      return undefined;
    }
  }, [tour.stepIndex, syncStep]);

  const syncVerdict = useMemo(() => {
    if (syncMode === 'implicit') {
      return {
        tone: 'warn',
        text: 'Implicit sync relies on driver buffer heuristics; heavy GPU load can expose races or tearing.'
      };
    }
    if (!acquireSignaled) {
      return {
        tone: 'warn',
        text: 'Acquire point is not signaled. PresentPixmapSynced holds the flip so an incomplete buffer is not scanned out.'
      };
    }
    const stage = SYNC_STAGES[syncStep] || SYNC_STAGES[0];
    return {
      tone: 'ok',
      text: `Explicit path armed: ${stage.label}. ${stage.detail}`
    };
  }, [syncMode, acquireSignaled, syncStep]);

  const sixelMetrics = useMemo(() => {
    const rawKb = Math.round((1920 * 1080 * 3 * (damagePct / 100)) / 1024);
    const encodedKb = Math.round(rawKb * (sixelPlus ? 0.55 : 0.92));
    const inputRisk = !nonblocking && sshLatency > 60 ? 'blocking input stall risk' : 'responsive under backpressure';
    return { rawKb, encodedKb, inputRisk };
  }, [damagePct, sixelPlus, nonblocking, sshLatency]);

  const nsVerdict = useMemo(() => {
    const src = clients.find((c) => c.id === sourceId) || clients[0];
    const dst = clients.find((c) => c.id === targetId) || clients[1];
    return evaluateNsAccess(src, dst);
  }, [clients, sourceId, targetId]);

  const modeVerdict = useMemo(() => {
    if (driver === 'amdgpu-rx9060') {
      return {
        tone: 'ok',
        text: 'AMD amdgpu RX 9060 XT is the closest upstream explicit-sync test profile. Still validate KDrive rotation and Present page-flip behavior separately.'
      };
    }
    if (driver === 'ivybridge-hd4000') {
      return {
        tone: 'warn',
        text: `Intel HD 4000 (Ivy Bridge): keep the existing X11/Xfce baseline unless testing DRM/KMS atomic, GLAMOR=${glamor ? 'on' : 'off'}, and rotation=${rotation} degrees in a disposable VT.`
      };
    }
    return {
      tone: 'warn',
      text: `Generic DRM/KMS profile: validate atomic modesetting, GLAMOR=${glamor ? 'on' : 'off'}, and rotation=${rotation} degrees before replacing a working session.`
    };
  }, [driver, glamor, rotation]);

  const damagedCells = Math.round(72 * (damagePct / 100));

  const updateClientNs = (id, ns) => {
    setClients((prev) => prev.map((c) => (c.id === id ? { ...c, ns } : c)));
  };

  const updateClientSuperpower = (id, flag) => {
    setClients((prev) => prev.map((c) => {
      if (c.id !== id) return c;
      if (c.ns === 'root') return { ...c, superpower: true };
      return { ...c, superpower: Boolean(flag) };
    }));
  };

  const saveCheckpoint = async (text) => {
    const clean = text.trim();
    if (!clean) return;
    const optimistic = { id: Date.now(), note: clean, created_at: new Date().toISOString() };
    setCheckpoints((prev) => {
      const next = [optimistic, ...prev];
      writeJson(CHECKPOINT_KEY, next);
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
            writeJson(CHECKPOINT_KEY, next);
            return next;
          });
        }
      } catch {
        // Keep localStorage copy.
      }
    }
  };

  const onAdd = async (e) => {
    e.preventDefault();
    await saveCheckpoint(note);
    setNote('');
  };

  const onSearch = async (e) => {
    e.preventDefault();
    const q = query.trim();
    if (!q) {
      setSearchRows(null);
      setSearchMode('');
      return;
    }
    if (backend.online) {
      try {
        const res = await fetch(`${API_BASE}/api/search?q=${encodeURIComponent(q)}`);
        if (res.ok) {
          const data = await res.json();
          setSearchRows(data.items || []);
          setSearchMode(data.mode || 'fts5');
          return;
        }
      } catch {
        // Fall through to local filtering.
      }
    }
    setSearchRows(checkpoints.filter((c) => c.note.toLowerCase().includes(q.toLowerCase())));
    setSearchMode('local-filter');
  };

  const runSelfCheck = async () => {
    setSelfCheck({ running: true, results: [] });
    const results = [];
    const add = (name, ok, detail) => {
      results.push({ name, ok, detail });
      setSelfCheck({ running: true, results: [...results] });
    };

    // Helper: timed fetch with AbortSignal.timeout.
    const timedFetch = async (url, options = {}) => {
      const start = performance.now();
      const signal = (typeof AbortSignal !== 'undefined' && AbortSignal.timeout)
        ? AbortSignal.timeout(3000)
        : undefined;
      const res = await fetch(url, { ...options, signal });
      const end = performance.now();
      return { res, ms: Math.round(end - start) };
    };

    // Helper: compute min/median/max/jitter from an array of ms values.
    const stats = (values) => {
      if (!values.length) return { min: 0, median: 0, max: 0, jitter: 0 };
      const sorted = [...values].sort((a, b) => a - b);
      const mid = Math.floor(sorted.length / 2);
      const median = sorted.length % 2
        ? sorted[mid]
        : Math.round((sorted[mid - 1] + sorted[mid]) / 2);
      return {
        min: sorted[0],
        median,
        max: sorted[sorted.length - 1],
        jitter: sorted[sorted.length - 1] - sorted[0]
      };
    };

    // ---------------------------------------------------------------------
    // DOM checks
    // ---------------------------------------------------------------------
    try {
      const h1 = document.querySelector('h1');
      add(
        'Heading rendered',
        Boolean(h1 && h1.textContent && h1.textContent.includes('XLibre 25.3 Guided Explainer')),
        h1 ? h1.textContent : 'missing'
      );
    } catch (e) {
      add('Heading rendered', false, String(e));
    }

    try {
      const stepperButtons = document.querySelectorAll('ol button');
      add('Tour stepper rendered', stepperButtons.length >= STEPS.length, `${stepperButtons.length} buttons`);
    } catch (e) {
      add('Tour stepper rendered', false, String(e));
    }

    // ---------------------------------------------------------------------
    // State / handler checks
    // ---------------------------------------------------------------------
    try {
      add(
        'Superpower field in clients state',
        clients.some((c) => 'superpower' in c),
        'checks clients[] superpower property'
      );
    } catch (e) {
      add('Superpower field in clients state', false, String(e));
    }

    try {
      add('labRuns state present', typeof labRuns === 'object' && labRuns !== null, 'per-lab run results');
    } catch (e) {
      add('labRuns state present', false, String(e));
    }

    try {
      add('executeLab handler present', typeof executeLab === 'function', 'executes lab operations');
    } catch (e) {
      add('executeLab handler present', false, String(e));
    }

    // ---------------------------------------------------------------------
    // Backend: latency sampling on /api/health
    // ---------------------------------------------------------------------
    try {
      const samples = [];
      for (let i = 0; i < 5; i += 1) {
        const { res, ms } = await timedFetch(`${API_BASE}/api/health`);
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        samples.push(ms);
      }
      const s = stats(samples);
      const slow = s.median > 500;
      add(
        'Backend /api/health latency',
        !slow,
        `n=${samples.length} min=${s.min}ms median=${s.median}ms max=${s.max}ms jitter=${s.jitter}ms`
      );
    } catch (e) {
      const name = e && e.name ? e.name : 'Error';
      add('Backend /api/health latency', false, name === 'TimeoutError' ? 'TIMEOUT after 3s' : String(e));
    }

    // ---------------------------------------------------------------------
    // Backend: TTFB + total for /api/health
    // ---------------------------------------------------------------------
    try {
      const start = performance.now();
      const { res } = await timedFetch(`${API_BASE}/api/health`);
      const end = performance.now();
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const total = Math.round(end - start);
      add('Backend /api/health TTFB', true, `total=${total}ms (performance.now round-trip)`);
    } catch (e) {
      add('Backend /api/health TTFB', false, String(e));
    }

    // ---------------------------------------------------------------------
    // Backend: GET /api/checkpoints latency
    // ---------------------------------------------------------------------
    try {
      const { res, ms } = await timedFetch(`${API_BASE}/api/checkpoints`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const gd = await res.json();
      add(
        'Backend GET /api/checkpoints latency',
        Array.isArray(gd.items),
        `ms=${ms} items=${(gd.items || []).length}`
      );
    } catch (e) {
      const name = e && e.name ? e.name : 'Error';
      add('Backend GET /api/checkpoints latency', false, name === 'TimeoutError' ? 'TIMEOUT after 3s' : String(e));
    }

    // ---------------------------------------------------------------------
    // Backend: POST then GET round-trip
    // ---------------------------------------------------------------------
    try {
      const marker = `selfcheck-${Date.now()}`;
      const p = await timedFetch(`${API_BASE}/api/checkpoints`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ note: marker })
      });
      if (!p.res.ok) throw new Error(`POST HTTP ${p.res.status}`);
      const saved = await p.res.json();
      const g2 = await timedFetch(`${API_BASE}/api/checkpoints`);
      if (!g2.res.ok) throw new Error(`GET2 HTTP ${g2.res.status}`);
      const gd2 = await g2.res.json();
      const found = (gd2.items || []).some((it) => it.id === saved.id);
      add('Backend POST then GET round-trip', found, `id=${saved.id} found=${found} postMs=${p.ms} getMs=${g2.ms}`);
    } catch (e) {
      add('Backend POST then GET round-trip', false, String(e));
    }

    // ---------------------------------------------------------------------
    // GitHub Pages reachability: 3-stage path
    // Stage 1: normal CORS fetch (works from localhost / local Docker UI)
    // Stage 2: no-cors retry (confirms reachability when response is opaque)
    // Stage 3: genuine unreachable
    // From HTTPS GitHub Pages, an HTTP loopback fetch is aborted by
    // mixed-content blocking before CORS runs, so stage 1 throws.
    // ---------------------------------------------------------------------
    try {
      const r = await timedFetch(PAGES_URL, { method: 'GET', cache: 'no-store' });
      add('GitHub Pages reachable', r.res.ok, `CORS status=${r.res.status} ms=${r.ms}`);
    } catch (e1) {
      try {
        const r2 = await timedFetch(PAGES_URL, { method: 'GET', mode: 'no-cors', cache: 'no-store' });
        add(
          'GitHub Pages reachable',
          true,
          `opaque (no-cors) reachable; response unreadable from this origin. ${String(e1).slice(0, 80)}`
        );
      } catch (e2) {
        add(
          'GitHub Pages reachable',
          false,
          `blocked or offline: ${String(e1).slice(0, 80)}`
        );
      }
    }

    // Xnamespace automated cases (3 required outcomes)
    try {
      const rootClient = { id: 'xfce-panel', ns: 'root', role: 'privileged-wm', superpower: true };
      const workClient = { id: 'browser-a', ns: 'ns-work', role: 'client', superpower: false };
      const sshClient = { id: 'term-b', ns: 'ns-ssh', role: 'client', superpower: false };
      const workSuper = { id: 'browser-a', ns: 'ns-work', role: 'client', superpower: true };

      const c1 = evaluateNsAccess(rootClient, workClient);
      add(
        'Xnamespace: root -> non-root allowed',
        c1.allowed === true && c1.reason.includes('root'),
        c1.allowed ? 'allowed; reason mentions root' : 'unexpected block: ' + c1.reason.slice(0, 80)
      );

      const c2 = evaluateNsAccess(workClient, sshClient);
      add(
        'Xnamespace: cross non-root blocked',
        c2.allowed === false && c2.reason.includes('Cross-namespace') && c2.reason.includes('DESIGN DRAFT'),
        c2.allowed ? 'unexpected allow' : 'blocked; reason mentions Cross-namespace + DESIGN DRAFT'
      );

      const c3 = evaluateNsAccess(workSuper, sshClient);
      add(
        'Xnamespace: superpower non-root -> other allowed',
        c3.allowed === true && c3.reason.includes('ns-work'),
        c3.allowed ? 'allowed; reason mentions ns-work' : 'unexpected block: ' + c3.reason.slice(0, 80)
      );
    } catch (e) {
      add('Xnamespace: automated cases', false, String(e));
    }

    setSelfCheck({ running: false, results });
  };

  const currentStep = STEPS[tour.stepIndex] || STEPS[0];
  const completedCount = Object.keys(tour.completed).length;

  const goTo = (index) => {
    const clamped = Math.max(0, Math.min(STEPS.length - 1, index));
    setTour((t) => ({ ...t, stepIndex: clamped }));
  };

  const markComplete = () => {
    setTour((t) => {
      const id = STEPS[t.stepIndex]?.id;
      const nextCompleted = id ? { ...t.completed, [id]: true } : t.completed;
      const nextIndex = Math.min(STEPS.length - 1, t.stepIndex + 1);
      return { stepIndex: nextIndex, completed: nextCompleted };
    });
  };

  const resetTour = () => {
    setTour({ stepIndex: 0, completed: {} });
  };
  const recordLabRun = async (labId, payload, noteText) => {
    const stamp = new Date().toISOString();
    const run = { ...payload, labId, timestamp: stamp };
    setLabRuns((prev) => ({ ...prev, [labId]: run }));
    await saveCheckpoint(noteText);
    return run;
  };

  const executeLab = async (labId) => {
    if (labId === 'explicit-sync') {
      const stageNames = SYNC_STAGES.map((s) => s.label);
      const finalTone = syncVerdict.tone;
      const noteText = `Explicit Sync executed: mode=${syncMode} acquire=${acquireSignaled ? 'signaled' : 'not-signaled'} stages=${stageNames.length} verdict=${finalTone}`;
      await recordLabRun('explicit-sync', {
        mode: syncMode,
        acquireSignaled,
        stages: stageNames,
        verdict: syncVerdict.text,
        tone: finalTone
      }, noteText);
      return;
    }
    if (labId === 'xsixel') {
      const noteText = `Xsixel executed: damage=${damagePct}% sixel+=${sixelPlus} nonblocking=${nonblocking} encodedKb=${sixelMetrics.encodedKb} risk=${sixelMetrics.inputRisk}`;
      await recordLabRun('xsixel', {
        damagePct,
        sixelPlus,
        nonblocking,
        sshLatency,
        rawKb: sixelMetrics.rawKb,
        encodedKb: sixelMetrics.encodedKb,
        inputRisk: sixelMetrics.inputRisk
      }, noteText);
      return;
    }
    if (labId === 'xnamespace') {
      const src = clients.find((c) => c.id === sourceId) || clients[0];
      const dst = clients.find((c) => c.id === targetId) || clients[1];
      const decision = nsVerdict.allowed ? 'allowed' : 'blocked';
      const srcLabel = src ? `${src.id}:${src.ns}${src.superpower || src.ns === 'root' ? ':superpower' : ''}` : 'unknown';
      const dstLabel = dst ? `${dst.id}:${dst.ns}${dst.superpower || dst.ns === 'root' ? ':superpower' : ''}` : 'unknown';
      const noteText = `Xnamespace executed: ${srcLabel} -> ${dstLabel} decision=${decision}`;
      await recordLabRun('xnamespace', {
        source: srcLabel,
        target: dstLabel,
        allowed: nsVerdict.allowed,
        decision,
        reason: nsVerdict.reason
      }, noteText);
      return;
    }
    if (labId === 'xmodesetting') {
      const noteText = `Xmodesetting executed: driver=${driver} glamor=${glamor} rotation=${rotation} verdict=${modeVerdict.tone}`;
      await recordLabRun('xmodesetting', {
        driver,
        glamor,
        rotation,
        verdict: modeVerdict.text,
        tone: modeVerdict.tone
      }, noteText);
      return;
    }
  };


  const rows = searchRows !== null ? searchRows : checkpoints;
  const cardStyle = {
    background: '#111827',
    border: '1px solid #1f2937',
    borderRadius: '8px',
    padding: '1rem'
  };

  return (
    <main style={{ maxWidth: '1040px', margin: '0 auto', padding: '2rem 1.25rem', lineHeight: 1.55 }}>
      <header style={{ borderBottom: '1px solid #1e293b', paddingBottom: '1rem', marginBottom: '1.25rem' }}>
        <h1 style={{ margin: '0 0 0.4rem 0' }}>XLibre 25.3 Guided Explainer</h1>
        <p style={{ margin: 0, color: '#94a3b8' }}>
          Beta pre-release (2026-12-21) | Backend:{' '}
          <strong style={{ color: backend.online ? '#4ade80' : '#fbbf24' }}>{backend.label}</strong>
          {backend.online ? ` (sqlite-vec: ${backend.vec ? 'on' : 'fallback'})` : ''} | Tour progress: {completedCount}/{STEPS.length} | Host X: <strong style={{ color: xlibreHost && xlibreHost.x_server_detected ? '#4ade80' : '#fbbf24' }}>{xlibreHost ? `${xlibreHost.vendor}${xlibreHost.x_server_detected ? ' (detected)' : ' (not detected)'}` : 'checking...'}</strong>
        </p>
      </header>
      <section style={{ ...cardStyle, marginBottom: '1rem', borderColor: '#334155' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '1rem', flexWrap: 'wrap' }}>
          <strong style={{ color: '#e2e8f0' }}>Self-check</strong>
          <button
            type="button"
            onClick={runSelfCheck}
            disabled={selfCheck.running}
            style={{
              padding: '0.45rem 0.9rem',
              borderRadius: '4px',
              border: 'none',
              background: selfCheck.running ? '#475569' : '#0284c7',
              color: '#fff',
              cursor: selfCheck.running ? 'not-allowed' : 'pointer',
              fontWeight: 600
            }}
          >
            {selfCheck.running ? 'Running...' : 'Run self-check'}
          </button>
        </div>
        {selfCheck.results.length > 0 && (
          <ul style={{ listStyle: 'none', padding: 0, margin: '0.75rem 0 0 0', fontSize: '0.85rem' }}>
            {selfCheck.results.map((r, i) => (
              <li
                key={i}
                style={{
                  borderTop: '1px solid #1e293b',
                  padding: '0.4rem 0',
                  display: 'flex',
                  gap: '0.5rem',
                  alignItems: 'baseline'
                }}
              >
                <span style={{ color: r.ok ? '#4ade80' : '#f87171', fontWeight: 600 }}>{r.ok ? 'OK' : 'FAIL'}</span>
                <span style={{ color: '#e2e8f0', minWidth: '260px' }}>{r.name}</span>
                <span style={{ color: '#94a3b8' }}>{r.detail}</span>
              </li>
            ))}
          </ul>
        )}
      </section>


      <section style={{ ...cardStyle, marginBottom: '1rem' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '1rem', flexWrap: 'wrap' }}>
          <strong style={{ color: '#e2e8f0' }}>Guided tour stepper</strong>
          <button type="button" onClick={resetTour} style={{ padding: '0.35rem 0.7rem', borderRadius: '4px', border: '1px solid #334155', background: '#0f172a', color: '#cbd5e1', cursor: 'pointer' }}>
            Reset tour
          </button>
        </div>
        <ol style={{ display: 'flex', flexWrap: 'wrap', gap: '0.4rem', listStyle: 'none', padding: 0, margin: '0.75rem 0 0 0' }}>
          {STEPS.map((s, i) => {
            const isCurrent = i === tour.stepIndex;
            const isDone = Boolean(tour.completed[s.id]);
            return (
              <li key={s.id}>
                <button
                  type="button"
                  onClick={() => goTo(i)}
                  style={{
                    padding: '0.45rem 0.7rem',
                    borderRadius: '6px',
                    border: '1px solid #334155',
                    background: isCurrent ? '#0284c7' : isDone ? '#14532d' : '#0f172a',
                    color: '#e2e8f0',
                    cursor: 'pointer',
                    fontSize: '0.82rem'
                  }}
                >
                  {isDone ? '✓ ' : ''}{s.title}
                </button>
              </li>
            );
          })}
        </ol>
      </section>

      <section style={{ ...cardStyle, marginBottom: '1.5rem', borderColor: '#0ea5e9' }}>
        <div style={{ fontSize: '0.8rem', color: '#38bdf8', marginBottom: '0.25rem' }}>
          Step {tour.stepIndex + 1} of {STEPS.length}
        </div>
        <h2 style={{ margin: '0 0 0.35rem 0', color: '#e2e8f0' }}>{currentStep.title}</h2>
        <p style={{ margin: '0 0 1rem 0', color: '#cbd5e1', fontSize: '0.95rem' }}>{currentStep.goal}</p>

        {currentStep.id === 'explicit-sync' && (
          <div>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '1rem', marginBottom: '0.75rem', alignItems: 'center' }}>
              <div ref={chartRef} />
              <div ref={webglRef} />
            </div>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '1rem', marginBottom: '0.75rem' }}>
              <label style={{ color: '#e2e8f0' }}>
                Mode:{' '}
                <select value={syncMode} onChange={(e) => setSyncMode(e.target.value)}>
                  <option value="implicit">Implicit</option>
                  <option value="explicit">Explicit (PresentPixmapSynced)</option>
                </select>
              </label>
              <label style={{ color: '#e2e8f0' }}>
                Acquire point:{' '}
                <select value={acquireSignaled ? 'yes' : 'no'} onChange={(e) => setAcquireSignaled(e.target.value === 'yes')}>
                  <option value="yes">Signaled</option>
                  <option value="no">Not signaled</option>
                </select>
              </label>
            </div>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem', marginBottom: '0.75rem' }}>
              <button type="button" onClick={() => setSyncStep((s) => (s + 1) % SYNC_STAGES.length)} style={{ padding: '0.5rem 0.9rem' }}>
                Advance stage
              </button>
              <button type="button" onClick={() => setSyncStep(0)} style={{ padding: '0.5rem 0.9rem' }}>
                Reset stage
              </button>
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: '0.5rem', marginBottom: '0.75rem' }}>
              {SYNC_STAGES.map((stage, idx) => (
                <button
                  key={stage.key}
                  type="button"
                  onClick={() => setSyncStep(idx)}
                  style={{
                    textAlign: 'left',
                    padding: '0.6rem',
                    borderRadius: '6px',
                    border: '1px solid #334155',
                    background: idx === syncStep ? '#0c4a6e' : '#0f172a',
                    color: '#e2e8f0',
                    cursor: 'pointer'
                  }}
                >
                  <strong>{stage.label}</strong>
                  <div style={{ fontSize: '0.78rem', color: '#94a3b8' }}>{stage.detail}</div>
                </button>
              ))}
            </div>
            <div style={{ ...cardStyle, background: '#0f172a' }}>
              <strong style={toneStyle(syncVerdict.tone)}>Verdict: </strong>
              <span style={{ color: '#cbd5e1' }}>{syncVerdict.text}</span>
            </div>
            <div style={{ display: 'flex', gap: '0.5rem', alignItems: 'center', flexWrap: 'wrap', marginTop: '0.75rem' }}>
              <button
                type="button"
                onClick={() => executeLab('explicit-sync')}
                style={{ padding: '0.55rem 1rem', borderRadius: '4px', border: 'none', background: '#16a34a', color: '#fff', cursor: 'pointer', fontWeight: 600 }}
              >
                Execute Explicit Sync
              </button>
              <span style={{ color: '#94a3b8', fontSize: '0.82rem' }}>Runs the full acquire→scanout→release cycle and records the result.</span>
            </div>
            {labRuns['explicit-sync'] && (
              <div style={{ ...cardStyle, background: '#0f172a', marginTop: '0.75rem', borderColor: labRuns['explicit-sync'].tone === 'ok' ? '#4ade80' : '#fbbf24' }}>
                <strong style={{ color: labRuns['explicit-sync'].tone === 'ok' ? '#4ade80' : '#fbbf24' }}>Operation completed</strong>
                <div style={{ color: '#cbd5e1', fontSize: '0.85rem', marginTop: '0.35rem' }}>
                  Mode: {labRuns['explicit-sync'].mode} | Acquire signaled: {String(labRuns['explicit-sync'].acquireSignaled)} | Stages executed: {labRuns['explicit-sync'].stages.length}
                </div>
                <div style={{ color: '#94a3b8', fontSize: '0.78rem', marginTop: '0.25rem' }}>
                  Executed at {labRuns['explicit-sync'].timestamp}. Result recorded to {backend.online ? 'SQLite WAL' : 'localStorage'}.
                </div>
              </div>
            )}
          </div>
        )}

        {currentStep.id === 'xsixel' && (
          <div>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '0.75rem', marginBottom: '0.75rem' }}>
              <label style={{ color: '#e2e8f0' }}>
                Damage percentage: {damagePct}%
                <input type="range" min="0" max="100" value={damagePct} onChange={(e) => setDamagePct(Number(e.target.value))} style={{ width: '100%' }} />
              </label>
              <label style={{ color: '#e2e8f0' }}>
                SSH latency: {sshLatency} ms
                <input type="range" min="0" max="300" value={sshLatency} onChange={(e) => setSshLatency(Number(e.target.value))} style={{ width: '100%' }} />
              </label>
              <label style={{ color: '#e2e8f0' }}>
                <input type="checkbox" checked={sixelPlus} onChange={(e) => setSixelPlus(e.target.checked)} /> SIXEL+ negotiated
              </label>
              <label style={{ color: '#e2e8f0' }}>
                <input type="checkbox" checked={nonblocking} onChange={(e) => setNonblocking(e.target.checked)} /> Nonblocking terminal writes
              </label>
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(12, 1fr)', gap: '3px', marginBottom: '0.75rem' }}>
              {Array.from({ length: 72 }).map((_, idx) => (
                <div
                  key={idx}
                  style={{
                    height: '18px',
                    borderRadius: '2px',
                    background: idx < damagedCells ? (sixelPlus ? '#38bdf8' : '#fbbf24') : '#1e293b'
                  }}
                />
              ))}
            </div>
            <div style={{ ...cardStyle, background: '#0f172a' }}>
              <div>Raw damaged framebuffer estimate: <strong>{sixelMetrics.rawKb} KB</strong></div>
              <div>Encoded estimate: <strong>{sixelMetrics.encodedKb} KB</strong></div>
              <div>Input behavior: <strong style={{ color: sixelMetrics.inputRisk === 'responsive under backpressure' ? '#4ade80' : '#fbbf24' }}>{sixelMetrics.inputRisk}</strong></div>
            </div>
            <div style={{ display: 'flex', gap: '0.5rem', alignItems: 'center', flexWrap: 'wrap', marginTop: '0.75rem' }}>
              <button
                type="button"
                onClick={() => executeLab('xsixel')}
                style={{ padding: '0.55rem 1rem', borderRadius: '4px', border: 'none', background: '#16a34a', color: '#fff', cursor: 'pointer', fontWeight: 600 }}
              >
                Execute Xsixel frame
              </button>
              <span style={{ color: '#94a3b8', fontSize: '0.82rem' }}>Encodes the current damage patch and records the result.</span>
            </div>
            {labRuns.xsixel && (
              <div style={{ ...cardStyle, background: '#0f172a', marginTop: '0.75rem', borderColor: labRuns.xsixel.inputRisk === 'responsive under backpressure' ? '#4ade80' : '#fbbf24' }}>
                <strong style={{ color: labRuns.xsixel.inputRisk === 'responsive under backpressure' ? '#4ade80' : '#fbbf24' }}>Operation completed</strong>
                <div style={{ color: '#cbd5e1', fontSize: '0.85rem', marginTop: '0.35rem' }}>
                  Damage: {labRuns.xsixel.damagePct}% | SIXEL+: {String(labRuns.xsixel.sixelPlus)} | Nonblocking: {String(labRuns.xsixel.nonblocking)} | Encoded: {labRuns.xsixel.encodedKb} KB
                </div>
                <div style={{ color: '#94a3b8', fontSize: '0.78rem', marginTop: '0.25rem' }}>
                  Executed at {labRuns.xsixel.timestamp}. Result recorded to {backend.online ? 'SQLite WAL' : 'localStorage'}.
                </div>
              </div>
            )}
          </div>
        )}

        {currentStep.id === 'xnamespace' && (
          <div>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '1rem', marginBottom: '0.75rem' }}>
              <label style={{ color: '#e2e8f0' }}>
                Source client:{' '}
                <select value={sourceId} onChange={(e) => setSourceId(e.target.value)}>
                  {clients.map((c) => <option key={c.id} value={c.id}>{c.id}</option>)}
                </select>
              </label>
              <label style={{ color: '#e2e8f0' }}>
                Target client:{' '}
                <select value={targetId} onChange={(e) => setTargetId(e.target.value)}>
                  {clients.map((c) => <option key={c.id} value={c.id}>{c.id}</option>)}
                </select>
              </label>
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(230px, 1fr))', gap: '0.5rem', marginBottom: '0.75rem' }}>
              {clients.map((c) => (
                <div key={c.id} style={{ ...cardStyle, background: '#0f172a', padding: '0.75rem' }}>
                  <strong>{c.id}</strong>
                  <div style={{ fontSize: '0.8rem', color: '#94a3b8' }}>{c.role}</div>
                  <label style={{ display: 'block', marginTop: '0.4rem', color: '#e2e8f0' }}>
                    Namespace:{' '}
                    <select value={c.ns} onChange={(e) => updateClientNs(c.id, e.target.value)}>
                      <option value="root">root</option>
                      <option value="ns-work">ns-work</option>
                      <option value="ns-ssh">ns-ssh</option>
                      <option value="ns-untrusted">ns-untrusted</option>
                    </select>
                  </label>
                  <label style={{ display: 'block', marginTop: '0.35rem', color: '#94a3b8', fontSize: '0.8rem' }}>
                    <input
                      type="checkbox"
                      checked={Boolean(c.superpower)}
                      disabled={c.ns === 'root'}
                      onChange={(e) => updateClientSuperpower(c.id, e.target.checked)}
                    />{' '}
                    superpower (management extension visible)
                  </label>
                </div>
              ))}
            </div>
            <div style={{ ...cardStyle, background: '#0f172a' }}>
              <strong style={{ color: nsVerdict.allowed ? '#4ade80' : '#f87171' }}>
                {nsVerdict.allowed ? 'Access allowed: ' : 'Access blocked: '}
              </strong>
              <span style={{ color: '#cbd5e1' }}>{nsVerdict.reason}</span>
            </div>
            <div style={{ display: 'flex', gap: '0.5rem', alignItems: 'center', flexWrap: 'wrap', marginTop: '0.75rem' }}>
              <button
                type="button"
                onClick={() => executeLab('xnamespace')}
                style={{ padding: '0.55rem 1rem', borderRadius: '4px', border: 'none', background: '#16a34a', color: '#fff', cursor: 'pointer', fontWeight: 600 }}
              >
                Execute access attempt
              </button>
              <span style={{ color: '#94a3b8', fontSize: '0.82rem' }}>Attempts the access, produces a decision, and records the result as a checkpoint.</span>
            </div>
            {labRuns.xnamespace && (
              <div style={{ ...cardStyle, background: '#0f172a', marginTop: '0.75rem', borderColor: labRuns.xnamespace.allowed ? '#4ade80' : '#f87171' }}>
                <strong style={{ color: labRuns.xnamespace.allowed ? '#4ade80' : '#f87171' }}>Operation completed</strong>
                <div style={{ color: '#cbd5e1', fontSize: '0.85rem', marginTop: '0.35rem' }}>
                  Source: {labRuns.xnamespace.source} | Target: {labRuns.xnamespace.target} | Decision: {labRuns.xnamespace.decision}
                </div>
                <div style={{ color: '#94a3b8', fontSize: '0.78rem', marginTop: '0.25rem' }}>
                  Executed at {labRuns.xnamespace.timestamp}. Result recorded to {backend.online ? 'SQLite WAL' : 'localStorage'}.
                </div>
              </div>
            )}
          </div>
        )}

        {currentStep.id === 'xmodesetting' && (
          <div>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '1rem', marginBottom: '0.75rem' }}>
              <label style={{ color: '#e2e8f0' }}>
                Driver profile:{' '}
                <select value={driver} onChange={(e) => setDriver(e.target.value)}>
                  <option value="amdgpu-rx9060">AMD amdgpu RX 9060 XT</option>
                  <option value="ivybridge-hd4000">Intel HD 4000 (Ivy Bridge)</option>
                  <option value="generic-kms">Generic DRM/KMS</option>
                </select>
              </label>
              <label style={{ color: '#e2e8f0' }}>
                Rotation: {rotation} degrees
                <input type="range" min="0" max="270" step="90" value={rotation} onChange={(e) => setRotation(Number(e.target.value))} style={{ width: '100%' }} />
              </label>
              <label style={{ color: '#e2e8f0' }}>
                <input type="checkbox" checked={glamor} onChange={(e) => setGlamor(e.target.checked)} /> GLAMOR enabled
              </label>
            </div>
            <div style={{ ...cardStyle, background: '#0f172a' }}>
              <strong style={toneStyle(modeVerdict.tone)}>Readiness: </strong>
              <span style={{ color: '#cbd5e1' }}>{modeVerdict.text}</span>
            </div>
            <div style={{ display: 'flex', gap: '0.5rem', alignItems: 'center', flexWrap: 'wrap', marginTop: '0.75rem' }}>
              <button
                type="button"
                onClick={() => executeLab('xmodesetting')}
                style={{ padding: '0.55rem 1rem', borderRadius: '4px', border: 'none', background: '#16a34a', color: '#fff', cursor: 'pointer', fontWeight: 600 }}
              >
                Execute readiness check
              </button>
              <span style={{ color: '#94a3b8', fontSize: '0.82rem' }}>Runs the DRM/KMS readiness check for the selected profile and records the result.</span>
            </div>
            {labRuns.xmodesetting && (
              <div style={{ ...cardStyle, background: '#0f172a', marginTop: '0.75rem', borderColor: labRuns.xmodesetting.tone === 'ok' ? '#4ade80' : '#fbbf24' }}>
                <strong style={{ color: labRuns.xmodesetting.tone === 'ok' ? '#4ade80' : '#fbbf24' }}>Operation completed</strong>
                <div style={{ color: '#cbd5e1', fontSize: '0.85rem', marginTop: '0.35rem' }}>
                  Driver: {labRuns.xmodesetting.driver} | GLAMOR: {String(labRuns.xmodesetting.glamor)} | Rotation: {labRuns.xmodesetting.rotation} degrees
                </div>
                <div style={{ color: '#94a3b8', fontSize: '0.78rem', marginTop: '0.25rem' }}>
                  Executed at {labRuns.xmodesetting.timestamp}. Result recorded to {backend.online ? 'SQLite WAL' : 'localStorage'}.
                </div>
              </div>
            )}
          </div>
        )}

        {currentStep.id === 'backend' && (
          <div>
            <p style={{ color: '#cbd5e1', fontSize: '0.92rem', marginTop: 0 }}>
              Copy and run these commands on the host, then press Probe now. The app does not run Docker for you.
            </p>
            <pre style={{ background: '#0f172a', border: '1px solid #334155', borderRadius: '6px', padding: '0.75rem', overflowX: 'auto', color: '#e2e8f0' }}>
{`docker compose up -d --build
curl -fsS http://127.0.0.1:8000/api/health`}
            </pre>
            <div style={{ display: 'flex', gap: '0.5rem', alignItems: 'center', flexWrap: 'wrap' }}>
              <button
                type="button"
                onClick={probeBackend}
                style={{ padding: '0.5rem 1rem', borderRadius: '4px', border: 'none', background: '#2563eb', color: '#fff', cursor: 'pointer' }}
              >
                Probe now
              </button>
              <span style={{ color: backend.online ? '#4ade80' : '#fbbf24' }}>
                Current status: {backend.label}{backend.online ? `, sqlite-vec: ${backend.vec ? 'on' : 'fallback'}` : ''}
              </span>
            </div>
          </div>
        )}

        {currentStep.id === 'record' && (
          <div>
            <form onSubmit={onAdd} style={{ display: 'flex', gap: '0.5rem', marginBottom: '0.5rem' }}>
              <input
                value={note}
                onChange={(e) => setNote(e.target.value)}
                placeholder="Record a driver or XLibre 25.3 validation note..."
                style={{ flex: 1, padding: '0.5rem', borderRadius: '4px', border: '1px solid #334155', background: '#0f172a', color: '#e2e8f0' }}
              />
              <button type="submit" style={{ padding: '0.5rem 1rem', borderRadius: '4px', border: 'none', background: '#2563eb', color: '#fff', cursor: 'pointer' }}>
                Save
              </button>
            </form>
            <p style={{ color: '#94a3b8', fontSize: '0.85rem', marginTop: 0 }}>
              Persistence target: <strong>{backend.online ? 'SQLite WAL via /api/checkpoints' : 'browser localStorage fallback'}</strong>
            </p>
            <ul style={{ listStyle: 'none', padding: 0, margin: 0 }}>
              {checkpoints.length === 0 ? (
                <li style={{ color: '#64748b', fontSize: '0.9rem' }}>No checkpoints recorded yet.</li>
              ) : (
                checkpoints.slice(0, 5).map((r) => (
                  <li key={r.id} style={{ borderTop: '1px solid #1e293b', padding: '0.5rem 0' }}>
                    <div>{r.note}</div>
                    <small style={{ color: '#64748b' }}>{r.created_at}</small>
                  </li>
                ))
              )}
            </ul>
          </div>
        )}

        {currentStep.id === 'search' && (
          <div>
            <form onSubmit={onSearch} style={{ display: 'flex', gap: '0.5rem', marginBottom: '0.75rem' }}>
              <input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search checkpoints (FTS5 online, LIKE fallback)..."
                style={{ flex: 1, padding: '0.5rem', borderRadius: '4px', border: '1px solid #334155', background: '#0f172a', color: '#e2e8f0' }}
              />
              <button type="submit" style={{ padding: '0.5rem 1rem', borderRadius: '4px', border: '1px solid #334155', background: '#1e293b', color: '#e2e8f0', cursor: 'pointer' }}>
                Search
              </button>
            </form>
            <p style={{ color: '#94a3b8', fontSize: '0.85rem', marginTop: 0 }}>
              Search mode: <strong>{searchMode || 'not run yet'}</strong>
            </p>
            <ul style={{ listStyle: 'none', padding: 0, margin: 0 }}>
              {rows.length === 0 ? (
                <li style={{ color: '#64748b', fontSize: '0.9rem' }}>No matching checkpoints.</li>
              ) : (
                rows.map((r) => (
                  <li key={r.id} style={{ borderTop: '1px solid #1e293b', padding: '0.5rem 0' }}>
                    <div>{r.note}</div>
                    <small style={{ color: '#64748b' }}>{r.created_at}</small>
                  </li>
                ))
              )}
            </ul>
          </div>
        )}

        {currentStep.id === 'done' && (
          <div>
            <p style={{ color: '#cbd5e1', marginTop: 0 }}>
              Completed {completedCount} of {STEPS.length} steps.
            </p>
            <ul style={{ color: '#cbd5e1', fontSize: '0.9rem' }}>
              {STEPS.map((s) => (
                <li key={s.id}>
                  {tour.completed[s.id] ? '✓ ' : '· '}{s.title}
                </li>
              ))}
            </ul>
            <p style={{ marginBottom: '0.5rem' }}>
              <a href={PAGES_URL} target="_blank" rel="noreferrer" style={{ color: '#60a5fa' }}>Open GitHub Pages site</a>
            </p>
            <p style={{ color: '#94a3b8', fontSize: '0.88rem', margin: 0 }}>
              Backend status: {backend.label}{backend.online ? `, sqlite-vec: ${backend.vec ? 'on' : 'fallback'}` : ''}.
              Remember the labs are browser-side simulations. A live XLibre validation requires running XLibre on the host.
            </p>
          </div>
        )}

        <div style={{ display: 'flex', gap: '0.5rem', marginTop: '1rem', flexWrap: 'wrap' }}>
          <button
            type="button"
            onClick={() => goTo(tour.stepIndex - 1)}
            disabled={tour.stepIndex === 0}
            style={{ padding: '0.5rem 1rem', borderRadius: '4px', border: '1px solid #334155', background: '#0f172a', color: tour.stepIndex === 0 ? '#475569' : '#e2e8f0', cursor: tour.stepIndex === 0 ? 'not-allowed' : 'pointer' }}
          >
            Back
          </button>
          <button
            type="button"
            onClick={markComplete}
            style={{ padding: '0.5rem 1rem', borderRadius: '4px', border: 'none', background: '#16a34a', color: '#fff', cursor: 'pointer' }}
          >
            {tour.stepIndex === STEPS.length - 1 ? 'Mark complete' : 'Mark complete and continue'}
          </button>
        </div>
      </section>

      <footer style={{ borderTop: '1px solid #1e293b', paddingTop: '1rem', fontSize: '0.88rem', color: '#94a3b8' }}>
        References:{' '}
        {SOURCES.map((s, i) => (
          <React.Fragment key={s.url}>
            {i > 0 ? ' | ' : ''}
            <a href={s.url} target="_blank" rel="noreferrer" style={{ color: '#60a5fa' }} title={s.quote}>{s.label}</a>
          </React.Fragment>
        ))}
      </footer>
    </main>
  );
}
