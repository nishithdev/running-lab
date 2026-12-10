// Running Lab — side-by-side fault vs fix scene. Reads window.FAULT_ID; deterministic (pure function of time).
(function () {
  const { MODES, makeStage, placeCam, makeRunner, poseRunner, world, toScreen, dashLine, setLine, phaseAt, ease, clamp01, R } = RL3D;
  const run = MODES.run, kf = f => run.KF.map(([p, t, s]) => [p, ...f(t, s)]);
  const CFG = {
    knee:    { view: 'side', A: { ...run, KF: [[0,24,22],[.15,13,-6],[.32,-22,-42],[.47,-6,-100],[.66,40,-18],[.86,32,26],[1,24,22]] }, B: run, part: 'knee', dy: -150 },
    heel:    { view: 'side', A: { ...MODES.over, toeUp: 26 }, B: { ...run, toeUp: -10 }, part: 'heel', dy: -170 },
    lean:    { view: 'side', A: { ...run, lean: 22 }, B: run, part: 'chest', dy: -40, helper: 'lean' },
    cadence: { view: 'side', A: { ...run, KF: kf((t, s) => [t * 1.3, s * 1.1]) }, B: run, rateA: 1.1, part: 'foot', dy: -170 },
    bounce:  { view: 'side', A: { ...run, bounce: 26 }, B: run, part: 'hip', dy: 40, helper: 'bounce' },
    drop:    { view: 'back', A: run, B: run, xA: { roll: 16 }, xB: { roll: 2 }, part: 'pelvis', dy: 70, helper: 'hips' },
    valgus:  { view: 'back', A: run, B: run, xA: { valgus: 22 }, xB: {}, part: 'knee', stance: true, dy: 60, helper: 'leg' },
    cross:   { view: 'front', A: run, B: run, xA: { cross: 40 }, xB: {}, part: 'hand', dy: 60, helper: 'mid' },
  };
  const ID = window.FAULT_ID, C = CFG[ID], Y0 = { side: 0, back: -90, front: 90 }[C.view], side = C.view === 'side';
  const st = makeStage(document.getElementById('stage'), 1920, 1080);
  const A = makeRunner('#a8352a'), B = makeRunner(); st.scene.add(A.root, B.root);
  const right = new THREE.Vector3(Math.cos(Y0 * R), 0, -Math.sin(Y0 * R)), D = side ? 1.05 : .78;
  const V = (x, y, z) => new THREE.Vector3(x, y, z);
  const head = o => o.torso.localToWorld(V(.01, .68, 0)), neck = o => o.torso.localToWorld(V(0, .55, 0));
  const stanceLeg = o => world(o.legs[0].foot).y <= world(o.legs[1].foot).y ? o.legs[0] : o.legs[1];
  const near = o => C.stance ? stanceLeg(o) : (side ? o.legs[0] : o.legs[C.view === 'back' ? 1 : 0]);
  const PART = {
    knee: o => world(near(o).thigh.userData.end), heel: o => world(near(o).heel), foot: o => world(near(o).foot),
    chest: o => o.torso.localToWorld(V(.05, .32, 0)), hip: o => world(o.pelvis), pelvis: o => world(o.pelvis),
    hand: o => world(o.arms[C.view === 'front' ? 0 : 1].fo.userData.end),
  };
  // helper guides, drawn as thick SVG lines from projected 3D points: [a, b, colour]
  let range = null;
  if (C.helper === 'bounce') { // head height range over one stride, per runner
    range = {}; [['A', A, C.A], ['B', B, C.B]].forEach(([k, o, M]) => { let lo = 9, hi = -9; for (let p = 0; p < 1; p += .01) { poseRunner(o, p, M); const y = head(o).y; lo = Math.min(lo, y); hi = Math.max(hi, y); } range[k] = [lo, hi]; });
  }
  function helpers(k, o) {
    const col = k === 'A' ? '#c63d2f' : '#1f6fd1', ink = '#151314', pv = world(o.pelvis), out = [];
    if (C.helper === 'lean') { out.push([pv, V(pv.x, pv.y + .85, pv.z), ink], [pv, neck(o), col]); }
    if (C.helper === 'bounce') { const [lo, hi] = range[k], x = o.root.position.x, z = o.root.position.z; const a0 = k === 'A' ? x + .2 : x - .85, a1 = a0 + .65; out.push([V(a0, hi, z), V(a1, hi, z), col], [V(a0, lo, z), V(a1, lo, z), col]); }
    if (C.helper === 'hips') { const a = world(o.legs[0].hip), b = world(o.legs[1].hip), m = a.clone().add(b).multiplyScalar(.5), d = b.clone().sub(a).multiplyScalar(1.9);
      out.push([V(m.x, m.y, m.z - Math.abs(d.z)), V(m.x, m.y, m.z + Math.abs(d.z)), ink], [m.clone().sub(d), m.clone().add(d), col]); }
    if (C.helper === 'leg') { const L = stanceLeg(o); out.push([world(L.hip), world(L.foot), ink]); }
    if (C.helper === 'mid') { const p = world(o.pelvis); out.push([V(p.x, .02, p.z), V(p.x, 1.85, p.z), ink]); }
    return out;
  }
  const $ = id => document.getElementById(id), tele = $('tele');
  const S0 = 2.8, S1 = 7.4;
  function renderAt(t) {
    const phB = phaseAt(t, 1.4, S0, S1, .2), phA = C.rateA ? phaseAt(t, C.rateA, S0, S1, .2) : phB, slow = clamp01(Math.min((t - S0 + .5) / .5, (S1 + .5 - t) / .5));
    poseRunner(A, phA, C.A, C.xA || {}); poseRunner(B, phB, C.B, C.xB || {});
    A.root.position.x = -D * right.x; A.root.position.z = -D * right.z; B.root.position.x = D * right.x; B.root.position.z = D * right.z;
    A.root.updateMatrixWorld(true); B.root.updateMatrixWorld(true);
    st.tex.offset.x = (phB * 2.7 / 24 * 5) % 5;
    const k = ease(t / 2.8), yaw = Y0 + 16 * (1 - k) + 5 * ease((t - 7.6) / 2.4);
    st.target.set(0, side ? .95 : 1.0, 0);
    placeCam(st, yaw, 8 - 2 * k + (side ? 0 : 3), (side ? 7.6 : 7.4) - .6 * ease((t - 2.6) / 1.5), 0, side ? -30 : -70);
    const show = Math.max(slow, clamp01((t - 1.4) / .6) * .7);
    st.r.render(st.scene, st.cam);
    const la = toScreen(st, head(A)), lb = toScreen(st, head(B)), ea = $('lab-a'), eb = $('lab-b');
    ea.style.left = (la.x - ea.offsetWidth - 40) + 'px'; ea.style.top = (la.y - 26) + 'px';
    eb.style.left = (lb.x + 40) + 'px'; eb.style.top = (lb.y - 26) + 'px';
    let svg = '';
    [...helpers('A', A), ...helpers('B', B)].forEach(([a, b, c]) => { const p = toScreen(st, a), q = toScreen(st, b);
      svg += `<line x1="${p.x}" y1="${p.y}" x2="${q.x}" y2="${q.y}" stroke="${c}" stroke-width="6" stroke-dasharray="${c === '#151314' ? '14 10' : 'none'}" stroke-linecap="round" opacity="${show * .9}"/>`; });
    [['co-a', PART[C.part](A), -1], ['co-b', PART[C.part](B), 1]].forEach(([id, p3, sg]) => { const p = toScreen(st, p3), el = $(id), x = p.x + sg * 60, y = p.y + C.dy;
      el.style.left = (sg < 0 ? x - el.offsetWidth : x) + 'px'; el.style.top = (y - 24) + 'px'; el.style.opacity = slow;
      svg += `<line x1="${p.x}" y1="${p.y}" x2="${x}" y2="${y}" stroke="#151314" stroke-width="3" opacity="${slow}"/><circle cx="${p.x}" cy="${p.y}" r="9" fill="#fff" stroke="#151314" stroke-width="3" opacity="${slow}"/>`; });
    tele.innerHTML = svg;
    const sp = $('speed'); sp.textContent = slow > .5 ? 'Slow motion 0.2×' : 'Real time 1×'; sp.className = 'badge' + (slow > .5 ? ' red' : '');
  }
  window.addEventListener('hf-seek', e => renderAt(e.detail.time));
  renderAt(window.__hfThreeTime || 0);
  window.__timelines = window.__timelines || {};
  const tl = gsap.timeline({ paused: true });
  tl.from('#h1', { y: 60, opacity: 0, duration: .7, ease: 'back.out(1.5)' }, .2)
    .from('#top .meta', { opacity: 0, x: -30, duration: .5, ease: 'power2.out' }, .1)
    .from('#rule', { scaleX: 0, duration: .6, ease: 'power2.inOut' }, .5)
    .from('.badges .badge', { y: -30, opacity: 0, duration: .5, stagger: .1, ease: 'power3.out' }, .4)
    .from('#lab-a, #lab-b', { y: -20, opacity: 0, duration: .5, stagger: .15, ease: 'power2.out' }, .9)
    .from('#cmp .col', { y: 60, opacity: 0, duration: .6, stagger: .15, ease: 'power3.out' }, 7.7)
    .to('#root', { opacity: 1, duration: .01 }, 9.99);
  window.__timelines[ID] = tl;
})();
