// Running Lab — deterministic 3D runner for HyperFrames renders.
// Everything is a pure function of time: no clocks, seeded noise only.
(function () {
  const R = Math.PI / 180;
  const MODES = {
    walk: { lean: 2, armK: .55, armOff: -2, elbow: 28, rate: .95, stride: 1.5,
      KF: [[0,20,19],[.15,8,4],[.35,-12,-14],[.55,-16,-42],[.72,6,-36],[.88,21,10],[1,20,19]] },
    jog: { lean: 4, armK: .85, armOff: 2, elbow: 92, rate: 1.36, stride: 2.1,
      KF: [[0,15,4],[.16,8,-12],[.32,-15,-30],[.5,-6,-74],[.68,26,-16],[.86,20,4],[1,15,4]] },
    run: { lean: 7, armK: 1.05, armOff: 4, elbow: 92, rate: 1.45, stride: 2.7,
      KF: [[0,22,6],[.15,12,-16],[.32,-22,-42],[.47,-6,-100],[.66,40,-18],[.86,34,14],[1,22,6]] },
  };
  MODES.over = { ...MODES.run, lean: 3, KF: [[0,32,27],[.15,14,-10],[.32,-20,-40],[.47,-6,-100],[.66,40,-8],[.86,36,26],[1,32,27]] };
  const lerp = (a, b, t) => a + (b - a) * (1 - Math.cos(Math.PI * t)) / 2;
  function legAt(KF, ph) { ph = ((ph % 1) + 1) % 1; for (let i = 0; i < KF.length - 1; i++) { const [a, t1, s1] = KF[i], [b, t2, s2] = KF[i + 1]; if (ph >= a && ph <= b) { const t = (ph - a) / (b - a); return [lerp(t1, t2, t), lerp(s1, s2, t)]; } } return [KF[0][1], KF[0][2]]; }
  function rng(seed) { let s = seed >>> 0; return () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296); }

  function trackTexture() {
    const c = document.createElement('canvas'); c.width = 1024; c.height = 256; const x = c.getContext('2d'), r = rng(7);
    x.fillStyle = '#c4473a'; x.fillRect(0, 0, 1024, 256);
    for (let i = 0; i < 6000; i++) { x.fillStyle = r() < .5 ? 'rgba(255,255,255,.06)' : 'rgba(0,0,0,.07)'; x.fillRect(r() * 1024, r() * 256, 2, 2); }
    x.fillStyle = 'rgba(255,255,255,.95)'; [20, 128, 236].forEach(y => x.fillRect(0, y - 3, 1024, 6));
    x.fillStyle = 'rgba(255,255,255,.3)'; for (let i = 0; i < 1024; i += 128) x.fillRect(i, 0, 4, 256);
    const t = new THREE.CanvasTexture(c); t.wrapS = t.wrapT = THREE.RepeatWrapping; t.repeat.set(5, 1); t.encoding = THREE.sRGBEncoding; t.anisotropy = 8; return t;
  }
  function makeStage(canvas, W, H) {
    const r = new THREE.WebGLRenderer({ canvas, antialias: true, preserveDrawingBuffer: true });
    r.setPixelRatio(1); r.setSize(W, H, false); r.shadowMap.enabled = true; r.shadowMap.type = THREE.PCFSoftShadowMap; r.outputEncoding = THREE.sRGBEncoding;
    const scene = new THREE.Scene(); scene.background = new THREE.Color('#f3f0ed'); scene.fog = new THREE.Fog('#f3f0ed', 8, 18);
    scene.add(new THREE.HemisphereLight(0xffffff, 0xcfc4bc, .85));
    const sun = new THREE.DirectionalLight(0xffffff, 1.1); sun.position.set(2.5, 5, 3.5); sun.castShadow = true; sun.shadow.mapSize.set(2048, 2048);
    Object.assign(sun.shadow.camera, { left: -3, right: 3, top: 3, bottom: -1.5, near: 1, far: 14 }); sun.shadow.bias = -.0004; scene.add(sun);
    const tex = trackTexture();
    const ground = new THREE.Mesh(new THREE.PlaneGeometry(24, 3.6), new THREE.MeshStandardMaterial({ map: tex, roughness: .95 })); ground.rotation.x = -Math.PI / 2; ground.receiveShadow = true; scene.add(ground);
    const infield = new THREE.Mesh(new THREE.PlaneGeometry(60, 30), new THREE.MeshStandardMaterial({ color: '#ebe7e2', roughness: 1 })); infield.rotation.x = -Math.PI / 2; infield.position.y = -.002; infield.receiveShadow = true; scene.add(infield);
    const cam = new THREE.PerspectiveCamera(28, W / H, .1, 60);
    return { r, scene, cam, tex, W, H, target: new THREE.Vector3(0, .9, 0) };
  }
  function placeCam(st, yaw, pitch, dist, shiftX, shiftY) {
    const y = yaw * R, p = pitch * R, t = st.target;
    st.cam.position.set(t.x + dist * Math.sin(y) * Math.cos(p), t.y + dist * Math.sin(p), t.z + dist * Math.cos(y) * Math.cos(p));
    st.cam.lookAt(t); st.cam.setViewOffset(st.W, st.H, shiftX || 0, shiftY || 0, st.W, st.H); st.cam.updateProjectionMatrix();
  }
  const mat = (c, o = 1) => new THREE.MeshStandardMaterial({ color: c, roughness: .55, transparent: o < 1, opacity: o });
  function limb(len, r1, r2, m) { const g = new THREE.Group(), c = new THREE.Mesh(new THREE.CylinderGeometry(r1, r2, len, 24), m); c.position.y = -len / 2; c.castShadow = true; g.add(c);
    const j = new THREE.Mesh(new THREE.SphereGeometry(r1 * 1.02, 24, 16), m); j.castShadow = true; g.add(j); const end = new THREE.Group(); end.position.y = -len; g.add(end); g.userData.end = end; return g; }
  // Runner faces +x, near side is +z. Segment groups hang along -y; rotation.z = angle from vertical-down, + = forward.
  function makeRunner(kit = '#2d3440', skin = '#d8c3b0', shoe = '#c63d2f') {
    const o = {}; o.root = new THREE.Group(); o.pelvis = new THREE.Group(); o.root.add(o.pelvis);
    const km = mat(kit), sk = mat(skin), sm = mat(shoe), wm = mat('#f4f1ee'); o.km = km;
    const pel = new THREE.Mesh(new THREE.SphereGeometry(.15, 28, 18), km); pel.scale.set(.85, .75, 1.25); pel.castShadow = true; o.pelvis.add(pel);
    o.torso = new THREE.Group(); o.pelvis.add(o.torso);
    const chest = new THREE.Mesh(new THREE.CylinderGeometry(.165, .135, .46, 28), km); chest.position.y = .27; chest.scale.set(.72, 1, 1.12); chest.castShadow = true; o.torso.add(chest);
    const neck = new THREE.Mesh(new THREE.CylinderGeometry(.045, .05, .1, 16), sk); neck.position.y = .55; o.torso.add(neck);
    const head = new THREE.Mesh(new THREE.SphereGeometry(.105, 32, 24), sk); head.position.set(.01, .68, 0); head.scale.set(1, 1.12, .95); head.castShadow = true; o.torso.add(head);
    o.legs = [0, 1].map(i => { const hip = new THREE.Group(); hip.position.set(0, -.03, i ? -.1 : .1); o.pelvis.add(hip);
      const thigh = limb(.44, .07, .052, sk); hip.add(thigh); const shorts = new THREE.Mesh(new THREE.CylinderGeometry(.08, .075, .2, 20), km); shorts.position.y = -.09; shorts.castShadow = true; thigh.add(shorts);
      const shin = limb(.43, .05, .036, sk); thigh.userData.end.add(shin); const foot = new THREE.Group(); shin.userData.end.add(foot);
      const sh = new THREE.Mesh(new THREE.BoxGeometry(.085, .27, .095), sm); sh.position.set(-.035, -.075, 0); sh.castShadow = true; foot.add(sh);
      const sole = new THREE.Mesh(new THREE.BoxGeometry(.025, .27, .098), wm); sole.position.set(-.088, -.075, 0); foot.add(sole);
      const heel = new THREE.Object3D(); heel.position.set(-.1, .06, 0); foot.add(heel); const toe = new THREE.Object3D(); toe.position.set(-.1, -.21, 0); foot.add(toe);
      return { hip, thigh, shin, foot, heel, toe }; });
    o.arms = [0, 1].map(i => { const s = new THREE.Group(); s.position.set(0, .47, i ? -.2 : .2); o.torso.add(s); const up = limb(.28, .048, .04, sk); s.add(up);
      const sl = new THREE.Mesh(new THREE.SphereGeometry(.058, 18, 12), km); sl.scale.set(1, 1.2, 1); sl.position.y = -.03; up.add(sl);
      const fo = limb(.26, .038, .032, sk); up.userData.end.add(fo); const hand = new THREE.Mesh(new THREE.SphereGeometry(.042, 18, 12), sk); hand.position.y = -.02; fo.userData.end.add(hand); return { s, up, fo }; });
    return o;
  }
  const _v = new THREE.Vector3();
  // x: { roll (hip drop deg), valgus (knee-in deg), cross (arm crossover deg) }. M.toeUp: extra toe-up deg at landing; M.bounce: extra vertical bob.
  function poseRunner(o, ph, M, x = {}) {
    const legs = [ph, ph + .5].map(p => legAt(M.KF, p)); o.root.position.y = 0; o.pelvis.rotation.set(0, 0, 0);
    const f = ((ph % 1) + 1) % 1, stanceNear = f < .36, a = Math.abs(Math.sin(2 * Math.PI * ph));
    legs.forEach(([t, s], i) => { const L = o.legs[i], p = ((ph + i * .5) % 1 + 1) % 1, d = Math.min(Math.abs(p - .02), 1 - Math.abs(p - .02)), k = Math.max(0, 1 - d / .14);
      const fa = Math.min(150, s + 100) + (M.toeUp || 0) * k * k;
      L.thigh.rotation.set(0, 0, t * R); L.shin.rotation.set(0, 0, (s - t) * R); L.foot.rotation.set(0, 0, (fa - s) * R);
      const stance = i === 0 ? stanceNear : !stanceNear;
      if (x.valgus && stance) { const sg = i ? -1 : 1; L.thigh.rotation.x = sg * x.valgus * a * R; L.shin.rotation.x = -sg * x.valgus * a * 1.6 * R; } });
    o.torso.rotation.set(0, 0, -M.lean * R);
    o.arms.forEach((A, i) => { const u = -M.armK * legs[i][0] + M.armOff; A.up.rotation.set(0, 0, (u + M.lean) * R); A.fo.rotation.set(0, 0, M.elbow * R);
      if (x.cross) { A.up.rotation.y = (i ? -1 : 1) * x.cross * R; A.fo.rotation.y = (i ? -1 : 1) * x.cross * .8 * R; } });
    if (x.roll) { o.pelvis.rotation.x = (stanceNear ? -1 : 1) * x.roll * a * R; o.torso.rotation.x = -o.pelvis.rotation.x * .6; }
    o.root.updateMatrixWorld(true); let min = 1e9; o.legs.forEach(L => [L.heel, L.toe].forEach(p => { p.getWorldPosition(_v); min = Math.min(min, _v.y); }));
    o.root.position.y = -min + .004 + (M.bounce ? M.bounce * .004 * a : 0); o.root.updateMatrixWorld(true);
  }
  const world = (obj) => obj.getWorldPosition(new THREE.Vector3());
  function toScreen(st, v) { const p = v.clone().project(st.cam); return { x: (p.x + 1) / 2 * st.W, y: (1 - p.y) / 2 * st.H }; }
  function dashLine(color) { const g = new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(), new THREE.Vector3()]); const l = new THREE.Line(g, new THREE.LineDashedMaterial({ color, dashSize: .05, gapSize: .035, transparent: true })); return l; }
  function setLine(l, a, b, op) { l.geometry.setFromPoints([a, b]); l.computeLineDistances(); l.material.opacity = op; l.visible = op > .01; }
  // phase from time with a slow-motion window [s0,s1] at factor f (eased in/out over e seconds)
  function phaseAt(t, rate, s0, s1, f, e = .5) {
    const sp = x => { if (x < s0 - e || x > s1 + e) return 1; if (x >= s0 && x <= s1) return f; const k = x < s0 ? (s0 - x) / e : (x - s1) / e; return f + (1 - f) * k; };
    const n = Math.ceil(t * 120); let acc = 0; for (let i = 0; i < n; i++) { const a = i / 120, b = Math.min(t, (i + 1) / 120); acc += sp((a + b) / 2) * (b - a); } return acc * rate;
  }
  const ease = (t) => t < 0 ? 0 : t > 1 ? 1 : t * t * (3 - 2 * t);
  const clamp01 = (x) => Math.max(0, Math.min(1, x));
  window.RL3D = { MODES, legAt, makeStage, placeCam, makeRunner, poseRunner, world, toScreen, dashLine, setLine, phaseAt, ease, clamp01, R };
})();
