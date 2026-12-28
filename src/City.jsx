import React, { useEffect, useRef, useState } from 'react';
import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { hierarchy, treemap, treemapSquarify } from 'd3';

// Every node is a square, every program a tower on it: its ground is its memory, its height the work of the processors.
// A tower keeps its color for its state, so a program with errors is seen at once, also a small one.
// An arc is a connection between programs of two nodes, as thick as it carries data.
// Loaded only when it is opened. Ref: https://threejs.org/docs/ and https://d3js.org/d3-hierarchy/treemap
const SIDE = 10; // of a node's square
const GAP = 2.6;
const HIGH = 4; // one whole processor
const COLORS = { calm: 0x338ced, idle: 0x274468, paused: 0x64748b, odd: 0xfbb315, bad: 0xdc3c3d, rest: 0x334155 };
const ARC = 0x00a888;
const stateOf = (r) => (r.rest ? 'rest' : r.bad ? 'bad' : r.odd ? 'odd' : r.state === 'T' ? 'paused' : r.cpu < 1 ? 'idle' : 'calm');

// The place of each tower. The order is that of the programs' numbers, so towers do not change places while they grow.
function places(list, node) {
  const mine = list.filter((r) => r.node === node.id);
  const large = new Set([...mine].sort((a, b) => (b.bad || b.odd || 0) - (a.bad || a.odd || 0) || b.cpu * 20 + b.mem - a.cpu * 20 - a.mem).slice(0, 36));
  const small = mine.filter((r) => !large.has(r));
  const rows = [...large].sort((a, b) => a.pid - b.pid);
  if (small.length) rows.push({ id: `${node.id}:rest`, node: node.id, rest: true, name: `${small.length} smaller programs`, cpu: small.reduce((s, r) => s + r.cpu, 0), mem: small.reduce((s, r) => s + r.mem, 0) });
  if (!rows.length) return [];
  const root = hierarchy({ children: rows }).sum((d) => (d.id ? Math.max(12, d.mem) : 0));
  return treemap().size([SIDE, SIDE]).tile(treemapSquarify).paddingInner(0.12).paddingOuter(0.2)(root).leaves().map((l) => ({ row: l.data, x: l.x0, z: l.y0, w: l.x1 - l.x0, d: l.y1 - l.y0 }));
}

export default function City({ nodes, list, links, picked, onPick, onLink, share, mb, net }) {
  const box = useRef(null);
  const tip = useRef(null);
  const view = useRef(null);
  const last = useRef({});
  const [error, setError] = useState('');
  const [over, setOver] = useState(null);
  const [slow, setSlow] = useState(false);
  last.current = { onPick, onLink };

  useEffect(() => {
    let renderer;
    try { renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true }); } catch (e) { setError(e.message); return undefined; }
    const place = box.current;
    // Without a driver for the card the processors draw. Then each picture costs a lot, so there are fewer of them.
    const gl = renderer.getContext();
    const by = gl.getExtension('WEBGL_debug_renderer_info');
    const plain = Boolean(by) && /swiftshader|llvmpipe|softpipe|software/i.test(gl.getParameter(by.UNMASKED_RENDERER_WEBGL));
    renderer.setPixelRatio(plain ? 1 : Math.min(2, window.devicePixelRatio));
    place.prepend(renderer.domElement);
    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(35, 2, 0.1, 400);
    scene.add(new THREE.AmbientLight(0xffffff, 1.5));
    const sun = new THREE.DirectionalLight(0xffffff, 2.2);
    sun.position.set(-6, 14, 9);
    scene.add(sun);
    const controls = new OrbitControls(camera, renderer.domElement);
    Object.assign(controls, { enableZoom: false, enablePan: false, maxPolarAngle: 1.45, minPolarAngle: 0.15 }); // the wheel goes on scrolling the page
    renderer.domElement.style.touchAction = 'pan-y';
    const cube = new THREE.BoxGeometry(1, 1, 1).translate(0.5, 0.5, 0.5);
    const edge = new THREE.EdgesGeometry(cube);
    const frame = new THREE.LineSegments(edge, new THREE.LineBasicMaterial({ color: 0xfde047, depthTest: false }));
    frame.renderOrder = 2;
    scene.add(frame);
    const v = { renderer, scene, camera, controls, cube, towers: new Map(), arcs: [], grounds: new Map(), labels: new Map(), frame: 0, far: 0, wide: SIDE, turned: false, slow: plain, seen: true, drawn: 0, late: 0 };
    view.current = v;
    const quick = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    let before = 0;
    let gaps = [];
    const draw = (now) => {
      v.frame = 0;
      if (!v.seen) return; // scrolled away: the next change after it is back draws it
      if (now - before < 1000) gaps = [...gaps.slice(-19), now - before]; // the time between pictures while it moves
      if (!v.slow && gaps.length === 20 && [...gaps].sort((a, b) => a - b)[10] > 45) { v.slow = true; setSlow(true); }
      v.drawn = now;
      const k = quick || v.slow ? 1 : 1 - Math.exp(-Math.min(100, now - before) / 160);
      before = now;
      let moving = false;
      v.towers.forEach((t, id) => {
        for (const [have, want] of [[t.mesh.position, t.at], [t.mesh.scale, t.size]]) {
          if (have.distanceToSquared(want) > 1e-4 && k < 1) { have.lerp(want, k); moving = true; } else have.copy(want);
        }
        if (t.gone && t.mesh.scale.y < 0.03) { scene.remove(t.mesh); t.mesh.material.dispose(); v.towers.delete(id); moving = true; }
      });
      const mine = v.towers.get(v.picked); // a yellow frame, so that its color goes on telling its state
      frame.visible = Boolean(mine && !mine.gone);
      if (mine) { frame.position.copy(mine.mesh.position); frame.scale.copy(mine.mesh.scale); }
      renderer.render(scene, camera);
      v.write();
      if (moving) v.kick();
    };
    v.kick = () => { if (!v.frame) v.frame = requestAnimationFrame(draw); }; // nothing is drawn while nothing changes
    // New numbers come from each node by itself. Where drawing is slow, those of all nodes go into one picture every 2 s.
    v.news = () => { if (!v.slow) v.kick(); else if (!v.late) v.late = setTimeout(() => { v.late = 0; v.kick(); }, Math.max(0, 2000 - (performance.now() - v.drawn))); };
    // Words over the picture. The important ones come first; one that would cover another is left out.
    const spot = new THREE.Vector3();
    v.write = () => {
      const [W, H] = [place.clientWidth, renderer.domElement.clientHeight];
      const taken = [];
      [...v.labels.values()].sort((a, b) => b.weight - a.weight).forEach((l) => {
        const t = l.tower && v.towers.get(l.tower);
        if (t) spot.set(t.mesh.position.x + t.mesh.scale.x / 2, t.mesh.scale.y + 0.1, t.mesh.position.z + t.mesh.scale.z / 2); else spot.copy(l.at);
        spot.project(camera);
        const [x, y] = [(spot.x + 1) * W / 2, (1 - spot.y) * H / 2];
        const [w, h] = [l.span.offsetWidth || 60, l.span.offsetHeight || 16];
        const me = [x - w / 2, y - h, x + w / 2, y];
        const free = me[0] > -4 && me[2] < W + 4 && me[1] > -4 && me[3] < H + 4 && taken.every((o) => me[2] < o[0] || me[0] > o[2] || me[3] < o[1] || me[1] > o[3]);
        l.span.style.transform = `translate(${me[0]}px,${me[1]}px)`;
        l.span.style.visibility = free ? 'visible' : 'hidden';
        if (free) taken.push(me);
      });
    };
    // As near as possible, with all nodes in the picture.
    v.all = () => {
      const way = camera.position.clone().sub(controls.target).normalize();
      const far = (n) => { camera.position.copy(controls.target).addScaledVector(way, n); camera.lookAt(controls.target); camera.updateMatrixWorld(); };
      const fits = () => [-1, 1].every((sx) => [-1.35, HIGH * 1.5].every((py) => [-SIDE / 2, SIDE / 2 + 0.6].every((z) => { spot.set(sx * v.wide / 2, py, z).project(camera); return Math.abs(spot.x) < 0.96 && Math.abs(spot.y) < 0.96; })));
      let [low, high] = [8, 120];
      for (let n = 0; n < 14; n += 1) { const half = (low + high) / 2; far(half); if (fits()) high = half; else low = half; }
      far(high); controls.update(); v.turned = false;
    };
    controls.addEventListener('start', () => { v.turned = true; });
    v.fit = () => {
      const w = Math.max(280, place.clientWidth);
      const h = Math.max(260, Math.min(480, w * 0.48));
      renderer.setSize(w, h);
      camera.aspect = w / h; camera.updateProjectionMatrix();
      if (!v.turned) v.all();
      v.kick();
    };
    const size = new ResizeObserver(v.fit);
    size.observe(place);
    const sight = new IntersectionObserver(([e]) => { v.seen = e.isIntersecting; if (v.seen) v.kick(); });
    sight.observe(place);
    if (plain) setSlow(true);
    controls.addEventListener('change', v.kick);
    const ray = new THREE.Raycaster();
    const at = (e) => {
      const r = renderer.domElement.getBoundingClientRect();
      ray.setFromCamera(new THREE.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, 1 - ((e.clientY - r.top) / r.height) * 2), camera);
      const hit = ray.intersectObjects([...v.arcs, ...[...v.towers.values()].filter((t) => !t.gone).map((t) => t.mesh)])[0];
      return hit && (hit.object.userData.link ? { link: hit.object.userData.link } : v.towers.get(hit.object.userData.id).row);
    };
    let down = null;
    const move = (e) => {
      const row = e.buttons ? null : at(e);
      renderer.domElement.style.cursor = row && !row.rest ? 'pointer' : 'grab';
      const r = place.getBoundingClientRect();
      if (tip.current) tip.current.style.transform = `translate(${Math.min(e.clientX - r.left + 14, r.width - 230)}px,${e.clientY - r.top + 14}px)`;
      setOver(row || null);
    };
    const press = (e) => { down = [e.clientX, e.clientY]; };
    const up = (e) => { const row = down && Math.hypot(e.clientX - down[0], e.clientY - down[1]) < 5 && at(e); down = null; if (row?.link) last.current.onLink(row.link); else if (row && !row.rest) last.current.onPick(row.id); };
    const leave = () => setOver(null);
    const el = renderer.domElement;
    for (const [name, what] of [['pointermove', move], ['pointerdown', press], ['pointerup', up], ['pointerleave', leave]]) el.addEventListener(name, what);
    return () => {
      cancelAnimationFrame(v.frame); v.frame = -1; clearTimeout(v.late); sight.disconnect();
      size.disconnect(); controls.dispose();
      v.towers.forEach((t) => t.mesh.material.dispose());
      v.labels.forEach((l) => l.span.remove());
      v.arcs.forEach((a) => { a.geometry.dispose(); a.material.dispose(); });
      v.grounds.forEach((g) => g.shapes.forEach((s) => { s.geometry.dispose(); s.material.dispose(); }));
      cube.dispose(); edge.dispose(); frame.material.dispose(); renderer.dispose(); renderer.forceContextLoss(); el.remove();
      view.current = null;
    };
  }, []);

  const label = (v, id, text, weight, more) => {
    const l = v.labels.get(id) || { span: document.createElement('span') };
    if (!l.span.isConnected) { l.span.className = 'on3d'; box.current.append(l.span); }
    if (l.span.textContent !== text) l.span.textContent = text;
    l.span.classList.toggle('strong', weight > 1e6);
    Object.assign(l, { weight, fresh: true }, more);
    v.labels.set(id, l);
  };

  useEffect(() => {
    const v = view.current;
    if (!v) return;
    v.labels.forEach((l) => { l.fresh = false; });
    v.towers.forEach((t) => { t.gone = true; t.size.setY(0.001); });
    v.grounds.forEach((g, id) => { if (!nodes.some((n) => n.id === id)) { g.shapes.forEach((s) => { v.scene.remove(s); s.geometry.dispose(); s.material.dispose(); }); v.grounds.delete(id); } });
    const wide = nodes.length * (SIDE + GAP) - GAP;
    nodes.forEach((node, n) => {
      const left = n * (SIDE + GAP) - wide / 2;
      if (!v.grounds.has(node.id)) {
        const ground = new THREE.Mesh(new THREE.BoxGeometry(SIDE, 0.2, SIDE), new THREE.MeshStandardMaterial({ color: 0x1e293b }));
        const corner = [[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]].map(([x, z]) => new THREE.Vector3((x - 0.5) * SIDE, HIGH, (z - 0.5) * SIDE));
        const ring = new THREE.Line(new THREE.BufferGeometry().setFromPoints(corner), new THREE.LineBasicMaterial({ color: 0x64748b }));
        v.scene.add(ground, ring);
        v.grounds.set(node.id, { shapes: [ground, ring] });
      }
      v.grounds.get(node.id).shapes.forEach((s) => s.position.set(left + SIDE / 2, s.isMesh ? -0.1 : 0, 0));
      label(v, `node:${node.id}`, node.text, 1e9, { at: new THREE.Vector3(left + SIDE / 2, -1.3, SIDE / 2 + 0.6), tower: '' });
      if (!n) label(v, 'ring', '100 % of one processor', 1e5, { at: new THREE.Vector3(left, HIGH + 0.15, -SIDE / 2), tower: '' });
      const all = places(list, node);
      const said = new Set([...all].filter((p) => !p.row.rest).sort((a, b) => b.row.cpu - a.row.cpu).slice(0, 4).filter((p) => p.row.cpu >= 3).map((p) => p.row.id));
      all.forEach(({ row, x, z, w, d }) => {
        let t = v.towers.get(row.id);
        if (!t) {
          t = { mesh: new THREE.Mesh(v.cube, new THREE.MeshStandardMaterial({ roughness: 0.65 })), at: new THREE.Vector3(), size: new THREE.Vector3() };
          t.mesh.userData.id = row.id;
          t.mesh.position.set(left + x, 0, z - SIDE / 2); t.mesh.scale.set(w, 0.001, d);
          v.scene.add(t.mesh); v.towers.set(row.id, t);
        }
        t.row = row; t.gone = false;
        t.at.set(left + x, 0, z - SIDE / 2);
        t.size.set(w, Math.max(0.08, (row.cpu / 100) * HIGH), d);
        t.mesh.material.color.setHex(COLORS[stateOf(row)]);
        const marked = row.bad || row.odd;
        if (said.has(row.id) || marked || row.id === picked) label(v, row.id, `${row.bad ? '✖ ' : row.odd ? '⚠ ' : ''}${row.name}${row.cpu >= 1 ? ` ${share(row.cpu)}` : ''}`, (row.id === picked ? 5e5 : 0) + (marked ? 2e4 : 0) + row.cpu, { tower: row.id });
      });
    });
    // The arcs, from the top of one tower to the top of the other; from the edge of the node where its program is not known.
    // One that did not change stays; making its shape again is the most work here.
    const old = new Map(v.arcs.map((a) => [a.userData.key, a]));
    v.arcs = [];
    const end = (node, run) => {
      const t = v.towers.get(`${node}:${run}`);
      if (t && !t.gone) return new THREE.Vector3(t.at.x + t.size.x / 2, t.size.y, t.at.z + t.size.z / 2);
      const n = nodes.findIndex((o) => o.id === node);
      return n < 0 ? null : new THREE.Vector3(n * (SIDE + GAP) - wide / 2 + SIDE / 2, 0, -SIDE / 2);
    };
    links.filter((l) => l.other).slice(0, 40).forEach((l, rank) => { // the busiest first
      const [a, b] = [end(l.node, l.run), end(l.other, l.orun)];
      if (!a || !b || l.node === l.other) return;
      const top = a.clone().lerp(b, 0.5).setY(Math.max(a.y, b.y) + 1.5 + a.distanceTo(b) * 0.16);
      const curve = new THREE.QuadraticBezierCurve3(a, top, b);
      const thick = Math.round((0.035 + 0.05 * Math.log10(1 + (l.up + l.down) / 500)) * 50) / 50;
      const shape = [l.node, l.run, l.name, l.other, l.orun, l.oname, l.port, thick, ...[a, b].flatMap((p) => p.toArray().map((n) => n.toFixed(1)))].join();
      const arc = old.get(shape) || new THREE.Mesh(new THREE.TubeGeometry(curve, 28, thick, 6), new THREE.MeshStandardMaterial({ color: ARC, emissive: ARC, emissiveIntensity: 0.35, transparent: true, opacity: l.up + l.down > 500 ? 0.95 : 0.4 }));
      old.delete(shape);
      arc.material.opacity = l.up + l.down > 500 ? 0.95 : 0.4;
      Object.assign(arc.userData, { link: l, key: shape });
      v.scene.add(arc); v.arcs.push(arc);
      if (l.up + l.down > 12500) label(v, `link:${l.node}:${l.run}:${l.other}:${l.orun}:${l.port}`, `${l.name} → ${l.oname} ${net(l.up + l.down)}`, rank < 2 ? 4e5 - rank : 1e4 - rank, { at: curve.getPoint(0.5), tower: '' });
    });
    old.forEach((a) => { v.scene.remove(a); a.geometry.dispose(); a.material.dispose(); });
    v.labels.forEach((l, id) => { if (!l.fresh) { l.span.remove(); v.labels.delete(id); } });
    if (v.far !== nodes.length) { // so that all of it is in the picture
      v.far = nodes.length;
      v.wide = wide;
      v.camera.position.set(-5, 21, 30);
      v.controls.target.set(0, 0.8, 0);
      v.all();
    }
    const now = v.picked !== picked;
    v.picked = picked;
    if (now) v.kick(); else v.news();
  }, [nodes, list, links, picked, error]);

  const nearer = (by) => { const v = view.current; v.turned = true; v.camera.position.sub(v.controls.target).multiplyScalar(by).clampLength(9, 120).add(v.controls.target); v.controls.update(); v.kick(); };
  if (error) return <p className="warn">This browser shows no 3D here ({error}). The table and the history show the same.</p>;
  return <figure>
    <div className="city" ref={box} role="img" aria-label={`Programs as towers on ${nodes.map((n) => n.text).join(', ')}. The table shows the same as text.`}>
      <div className="tip" ref={tip} hidden={!over}>{over?.link ? <><strong>{net(over.link.up)}</strong> there, <strong>{net(over.link.down)}</strong> back<br />{over.link.name} → {over.link.oname}, port {over.link.port}</> : over && <><strong>{share(over.cpu)}</strong> processor, <strong>{mb(over.mem)}</strong><br />{over.name}{over.gpu > 0 && <><br />graphics card {share(over.gpu)}</>}{Boolean(over.bad || over.odd) && <><br />in 10 minutes: {over.bad || 0} errors, {over.odd || 0} warnings</>}</>}</div></div>
    <figcaption className="row"><span>Ground: memory. Height: processor. Arcs: who talks to whom. Drag to turn, choose a tower or an arc{slow && '. Drawing is slow here, so it moves in steps and spares the processors'}.</span>
      <span className="keys"><i style={{ background: '#338ced' }} />works <i style={{ background: '#274468' }} />idle <i style={{ background: '#64748b' }} />paused <i style={{ background: '#fbb315' }} />⚠ warnings <i style={{ background: '#dc3c3d' }} />✖ errors in the last 10 minutes <i style={{ background: '#00a888' }} />connection</span>
      <span className="tools"><button type="button" className="small" onClick={() => nearer(0.8)}>Closer</button><button type="button" className="small" onClick={() => nearer(1.25)}>Farther</button></span></figcaption></figure>;
}
