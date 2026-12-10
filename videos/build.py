"""Generates the Running Lab HyperFrames compositions (walk / jog / run / overstride)."""
import json, pathlib

HERE = pathlib.Path(__file__).parent

HEAD = """<!doctype html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=1920, height=1080">
<title>{title}</title>
<script src="https://cdn.jsdelivr.net/npm/gsap@3.14.2/dist/gsap.min.js"></script>
<script src="https://cdn.jsdelivr.net/npm/three@0.128.0/build/three.min.js"></script>
<script src="runner3d.js"></script>
<style>
  body {{ margin: 0; background: #f3f0ed; }}
  #root {{ position: relative; width: 1920px; height: 1080px; overflow: hidden; font-family: Montserrat, sans-serif; color: #151314; }}
  .clip {{ position: absolute; inset: 0; }}
  #stage {{ position: absolute; inset: 0; width: 1920px; height: 1080px; display: block; }}
  #tele {{ position: absolute; inset: 0; width: 1920px; height: 1080px; }}
  .mono {{ font-family: "IBM Plex Mono", monospace; }}
  .panel {{ position: absolute; left: 0; top: 0; bottom: 0; width: 640px; box-sizing: border-box; padding: 96px 64px 96px 88px;
           background: rgba(255,255,255,.93); border-right: 3px solid #151314; display: flex; flex-direction: column; gap: 26px; }}
  .meta {{ font-size: 22px; color: #6b6563; letter-spacing: .04em; display: flex; justify-content: space-between; }}
  .meta b {{ color: #c63d2f; font-weight: 600; }}
  h1 {{ font-family: Oswald, sans-serif; font-weight: 700; font-size: 200px; line-height: .9; margin: 6px 0 0; letter-spacing: -.01em; }}
  .rule {{ width: 150px; height: 12px; background: #c63d2f; transform-origin: left center; }}
  .sub {{ font-size: 34px; line-height: 1.25; font-weight: 600; max-width: 470px; }}
  .stats {{ margin-top: auto; display: flex; flex-direction: column; gap: 22px; }}
  .stat {{ display: grid; grid-template-columns: 1fr auto; align-items: end; row-gap: 8px; }}
  .stat .k {{ font-size: 22px; color: #6b6563; }}
  .stat .v {{ font-family: Oswald, sans-serif; font-weight: 600; font-size: 52px; line-height: 1; text-align: right; }}
  .stat .v small {{ font-size: 26px; font-weight: 400; color: #6b6563; margin-left: 6px; }}
  .scale {{ grid-column: 1 / -1; position: relative; height: 14px; background: #ebe6e2; border-radius: 7px; overflow: hidden; }}
  .scale i {{ position: absolute; top: 0; bottom: 0; background: #c63d2f; border-radius: 7px; transform-origin: left center; }}
  .badges {{ position: absolute; right: 64px; top: 64px; display: flex; gap: 14px; }}
  .badge {{ font-size: 24px; padding: 12px 20px; border-radius: 999px; background: #151314; color: #fff; font-weight: 600; }}
  .badge.red {{ background: #c63d2f; }}
  .badge.light {{ background: rgba(255,255,255,.92); color: #151314; border: 2px solid #151314; }}
  .cue {{ position: absolute; left: 720px; right: 64px; bottom: 150px; display: flex; gap: 28px; align-items: baseline; }}
  .cue .ph {{ font-family: Oswald, sans-serif; font-weight: 700; font-size: 60px; white-space: nowrap; background: #151314; color: #fff; padding: 2px 20px 6px; border-radius: 8px; }}
  .cue .tx {{ font-size: 32px; font-weight: 500; line-height: 1.3; max-width: 820px; background: rgba(255,255,255,.85); padding: 8px 16px; border-radius: 8px; }}
  .tracker {{ position: absolute; left: 720px; right: 64px; bottom: 64px; height: 56px; display: flex; gap: 6px; }}
  .seg {{ position: relative; flex: 1; background: rgba(255,255,255,.9); border: 2px solid #151314; border-radius: 6px; overflow: hidden; }}
  .seg span {{ position: absolute; left: 16px; top: 50%; transform: translateY(-50%); font-size: 22px; font-weight: 600; z-index: 2; }}
  .seg i {{ position: absolute; left: 0; right: 0; bottom: 0; height: 10px; background: #c63d2f; transform-origin: left center; transform: scaleX(0); }}
  .seg.on {{ border-color: #c63d2f; border-width: 3px; }} .seg.on span {{ color: #c63d2f; }}
  .callout {{ position: absolute; font-size: 26px; font-weight: 600; padding: 10px 18px; border-radius: 8px; background: #151314; color: #fff; white-space: nowrap; }}
  .callout.blue {{ background: #1f6fd1; }}
  .callout.red {{ background: #c63d2f; }}
  .reg {{ position: absolute; width: 28px; height: 28px; border-color: #151314; border-style: solid; opacity: .55; }}
  .ghost {{ position: absolute; right: 40px; bottom: 210px; font-family: Oswald, sans-serif; font-weight: 700; font-size: 420px; line-height: .8; color: rgba(198,61,47,.13); }}
  .note {{ position: absolute; right: 64px; bottom: 26px; font-size: 18px; color: #6b6563; }}
</style>
</head>
<body>
"""

MODE = {
  "walk": dict(title="Walk", sub="Tall and relaxed. Heel first, roll through to the toes.", lane="1",
    stats=[("Cadence", "110–130", "spm", 90, 190, 110, 130), ("Lean", "0–3", "°", 0, 15, 0, 3), ("Effort", "2–3", "/ 10", 0, 10, 2, 3)],
    phases=[("Heel strike", 0, "Heel touches first, a short step ahead of the hips, toes up."), ("Mid-stance", .18, "Foot rolls flat under the hips. One foot is always on the ground."),
            ("Toe-off", .38, "Peel off through the ball of the foot and big toe."), ("Swing", .65, "Knee swings through low; lift the toes so you don't scuff.")],
    calls={"lean": "Upright, 0–3°", "elbow": "Elbow soft", "knee": "Knee nearly straight at heel strike", "foot": "Heel first, just ahead of hips"}),
  "jog": dict(title="Jog", sub="Short, low, quiet steps that land under the hips.", lane="2",
    stats=[("Cadence", "160–170", "spm", 90, 190, 160, 170), ("Lean", "3–5", "°", 0, 15, 3, 5), ("Effort", "3–4", "/ 10", 0, 10, 3, 4)],
    phases=[("Landing", 0, "Land softly under the hips: midfoot or a light heel, never reaching."), ("Mid-stance", .16, "Foot directly under the hips; small lean from the ankles."),
            ("Push-off", .32, "Easy push back, not up. Low bounce."), ("Swing", .5, "Heel lifts a little; short stride, relaxed enough to talk.")],
    calls={"lean": "Lean 3–5° from ankles", "elbow": "Elbow ~90°", "knee": "Knee bent on landing", "foot": "Midfoot under hips"}),
  "run": dict(title="Run", sub="Lean from the ankles, land under the hips, quick light feet.", lane="3",
    stats=[("Cadence", "165–185", "spm", 90, 190, 165, 185), ("Lean", "5–10", "°", 0, 15, 5, 10), ("Easy effort", "4–5", "/ 10", 0, 10, 4, 5)],
    phases=[("Landing", 0, "Foot lands just ahead of the hips, under the knee. Knee soft, about 160°."), ("Mid-stance", .15, "Foot under the hips; knee bends to absorb; hips high and level."),
            ("Push-off", .32, "Hip extends behind you; push back through the big toe, not up."), ("Swing", .6, "Heel folds toward the seat; knee drives forward, not high.")],
    calls={"lean": "Lean 5–10° from ankles", "elbow": "Elbow ~90°", "knee": "Knee soft, ~160°", "foot": "Foot lands under hips"}),
}

def mode_html(key):
    m = MODE[key]
    stats = "".join(
        f'<div class="stat"><span class="k mono">{k}</span><span class="v">{v}<small>{u}</small></span>'
        f'<div class="scale"><i style="left:{(a-lo)/(hi-lo)*100:.1f}%;width:{max(3,(b-a)/(hi-lo)*100):.1f}%"></i></div></div>'
        for k, v, u, lo, hi, a, b in m["stats"])
    segs = "".join(f'<div class="seg" id="seg{i}"><i></i><span>{p[0]}</span></div>' for i, p in enumerate(m["phases"]))
    calls = "".join(f'<div class="callout{" blue" if c=="foot" else ""}" id="co-{c}">{t}</div>' for c, t in m["calls"].items())
    body = f"""<div id="root" data-composition-id="{key}" data-width="1920" data-height="1080" data-duration="12">
  <div id="bg" class="clip" data-start="0" data-duration="12" data-track-index="0"><canvas id="stage" width="1920" height="1080"></canvas></div>
  <div id="ui" class="clip" data-start="0" data-duration="12" data-track-index="1">
    <div class="ghost">{m["lane"]}</div>
    <svg id="tele" viewBox="0 0 1920 1080"></svg>
    {calls}
    <aside class="panel" id="panel">
      <div class="meta mono"><span>RUNNING LAB · FORM</span><b>LANE {m["lane"]}</b></div>
      <h1 id="h1">{m["title"]}</h1>
      <div class="rule" id="rule"></div>
      <div class="sub" id="sub">{m["sub"]}</div>
      <div class="stats" id="stats">{stats}</div>
    </aside>
    <div class="badges"><span class="badge light" id="cam">Side view</span><span class="badge" id="speed">Real time 1×</span></div>
    <div class="cue" id="cue"><span class="ph" id="cuePh"></span><span class="tx" id="cueTx"></span></div>
    <div class="tracker" id="tracker">{segs}</div>
    <div class="reg" style="right:24px;top:24px;border-width:3px 3px 0 0"></div>
    <div class="reg" style="right:24px;bottom:24px;border-width:0 3px 3px 0"></div>
    <div class="note mono">3D model of good form · not footage</div>
  </div>
</div>
<script>
(() => {{
  const ID = {json.dumps(key)}, PHASES = {json.dumps(m["phases"])};
  const {{MODES, makeStage, placeCam, makeRunner, poseRunner, world, toScreen, dashLine, setLine, phaseAt, ease, clamp01}} = RL3D;
  const M = MODES[ID], st = makeStage(document.getElementById('stage'), 1920, 1080);
  const man = makeRunner(); st.scene.add(man.root);
  const plumb = dashLine('#c63d2f'); st.scene.add(plumb);
  const ring = new THREE.Mesh(new THREE.RingGeometry(.1, .15, 48), new THREE.MeshBasicMaterial({{ color: '#1f6fd1', transparent: true }})); ring.rotation.x = -Math.PI / 2; ring.position.y = .004; st.scene.add(ring);
  const S0 = 3.6, S1 = 8.4; // slow-motion window
  const tele = document.getElementById('tele'), co = k => document.getElementById('co-' + k);
  const OFF = {{ lean: [-360, -70], elbow: [90, 10], knee: [100, -10], foot: [-420, -110] }};
  function renderAt(t) {{
    const ph = phaseAt(t, M.rate, S0, S1, .25), slow = clamp01(Math.min((t - S0 + .5) / .5, (S1 + .5 - t) / .5));
    poseRunner(man, ph, M);
    st.tex.offset.x = (ph * M.stride / 24 * 5) % 5;
    let yaw, pitch, dist;
    if (t < 3.2) {{ const k = ease(t / 3.2); yaw = 32 - 32 * k; pitch = 12 - 5 * k; dist = 6.8 - .4 * k; }}
    else if (t < 8.8) {{ const k = ease((t - 3.2) / 1.2); yaw = 0; pitch = 7; dist = 6.4 - .45 * k; }}
    else {{ const k = ease((t - 8.8) / 3.2); yaw = 72 * k; pitch = 7 + 6 * k; dist = 5.95 + .6 * k; }}
    placeCam(st, yaw, pitch, dist, -330, 110);
    const hip = world(man.legs[0].hip), g = new THREE.Vector3(hip.x, .004, hip.z);
    setLine(plumb, hip, g, slow); ring.material.opacity = .9 * slow; ring.position.set(hip.x + .07, .004, hip.z);
    st.r.render(st.scene, st.cam);
    // telestrator callouts during slow motion
    const pts = {{ lean: world(man.arms[0].s), elbow: world(man.arms[0].up.userData.end), knee: world(man.legs[0].thigh.userData.end), foot: world(man.legs[0].foot) }};
    let svg = '';
    for (const k in pts) {{ const el = co(k); if (!el) continue; const p = toScreen(st, pts[k]), o = OFF[k], x = p.x + o[0], y = p.y + o[1];
      el.style.left = x + 'px'; el.style.top = (y - 24) + 'px'; el.style.opacity = slow;
      svg += `<line x1="${{p.x}}" y1="${{p.y}}" x2="${{x}}" y2="${{y}}" stroke="#151314" stroke-width="3" opacity="${{slow}}"/><circle cx="${{p.x}}" cy="${{p.y}}" r="9" fill="#fff" stroke="#151314" stroke-width="3" opacity="${{slow}}"/>`; }}
    tele.innerHTML = svg;
    // phase tracker + cue
    const f = ((ph % 1) + 1) % 1; let cur = PHASES.length - 1; for (let i = 0; i < PHASES.length; i++) if (f >= PHASES[i][1]) cur = i;
    PHASES.forEach((p, i) => {{ const a = p[1], b = i + 1 < PHASES.length ? PHASES[i + 1][1] : 1; const seg = document.getElementById('seg' + i);
      seg.classList.toggle('on', i === cur); seg.querySelector('i').style.transform = `scaleX(${{i === cur ? clamp01((f - a) / (b - a)) : 0}})`; }});
    document.getElementById('cuePh').textContent = PHASES[cur][0]; document.getElementById('cueTx').textContent = PHASES[cur][2];
    const sp = document.getElementById('speed'); sp.textContent = slow > .5 ? 'Slow motion 0.25×' : 'Real time 1×'; sp.className = 'badge' + (slow > .5 ? ' red' : '');
    document.getElementById('cam').textContent = yaw < 8 ? 'Side view' : yaw < 50 ? 'Three-quarter view' : 'Front three-quarter view';
  }}
  window.addEventListener('hf-seek', e => renderAt(e.detail.time));
  renderAt(window.__hfThreeTime || 0);
  window.__timelines = window.__timelines || {{}};
  const tl = gsap.timeline({{ paused: true }});
  tl.from('#panel', {{ x: -660, duration: .8, ease: 'power3.out' }}, 0)
    .from('#h1', {{ y: 80, opacity: 0, duration: .7, ease: 'back.out(1.6)' }}, .35)
    .from('#rule', {{ scaleX: 0, duration: .6, ease: 'power2.inOut' }}, .6)
    .from('#sub', {{ x: -40, opacity: 0, duration: .6, ease: 'power2.out' }}, .75)
    .from('#stats .stat', {{ y: 30, opacity: 0, duration: .5, stagger: .12, ease: 'power2.out' }}, .95)
    .from('#stats .scale i', {{ scaleX: 0, duration: .7, stagger: .12, ease: 'expo.out' }}, 1.1)
    .from('.badges .badge', {{ y: -30, opacity: 0, duration: .5, stagger: .1, ease: 'power3.out' }}, .5)
    .from('#tracker .seg', {{ y: 40, opacity: 0, duration: .45, stagger: .07, ease: 'power2.out' }}, 1.0)
    .from('#cue', {{ opacity: 0, x: 40, duration: .5, ease: 'power2.out' }}, 1.3)
    .from('.ghost', {{ opacity: 0, scale: .9, duration: 1.2, ease: 'sine.out' }}, .2)
    .to('#root', {{ opacity: 1, duration: .01 }}, 11.99);
  window.__timelines[ID] = tl;
}})();
</script>
</body>
</html>
"""
    return HEAD.format(title=f"Running Lab — {m['title']}") + body


def over_html():
    body = """<div id="root" data-composition-id="overstride" data-width="1920" data-height="1080" data-duration="11">
  <div id="bg" class="clip" data-start="0" data-duration="11" data-track-index="0"><canvas id="stage" width="1920" height="1080"></canvas></div>
  <div id="ui" class="clip" data-start="0" data-duration="11" data-track-index="1">
    <svg id="tele" viewBox="0 0 1920 1080"></svg>
    <div class="callout red" id="lab-a">Overstride</div>
    <div class="callout blue" id="lab-b">Under the hips</div>
    <div class="callout red" id="co-a">Foot far ahead · knee straight</div>
    <div class="callout blue" id="co-b">Foot under hips · knee bent</div>
    <header class="top" id="top">
      <div class="meta mono" style="max-width:760px"><span>RUNNING LAB · LANDING CHECK</span><b>SIDE VIEW</b></div>
      <h1 id="h1" style="font-size:120px">Where your foot lands</h1>
      <div class="rule" id="rule"></div>
    </header>
    <div class="badges"><span class="badge" id="speed">Real time 1×</span></div>
    <div class="cmp" id="cmp">
      <div class="col a"><span class="mono k">REACHING AHEAD</span><b>Brakes every step</b><span>Loads the knee and shin; often comes with low cadence.</span></div>
      <div class="col b"><span class="mono k">LANDING UNDER YOU</span><b>Keeps momentum</b><span>Bent knee absorbs impact. Fix: shorter, quicker steps (+5% cadence).</span></div>
    </div>
    <div class="reg" style="right:24px;top:24px;border-width:3px 3px 0 0"></div>
    <div class="reg" style="left:24px;bottom:24px;border-width:0 0 3px 3px"></div>
  </div>
</div>
<style>
  .top { position: absolute; left: 88px; top: 72px; display: flex; flex-direction: column; gap: 18px; }
  .cmp { position: absolute; left: 88px; right: 88px; bottom: 64px; display: grid; grid-template-columns: 1fr 1fr; gap: 24px; }
  .cmp .col { background: rgba(255,255,255,.93); border: 3px solid #151314; border-radius: 10px; padding: 26px 32px; display: flex; flex-direction: column; gap: 8px; font-size: 28px; line-height: 1.3; }
  .cmp .col.a { border-left: 14px solid #c63d2f; } .cmp .col.b { border-left: 14px solid #1f6fd1; }
  .cmp .k { font-size: 22px; color: #6b6563; } .cmp b { font-family: Oswald, sans-serif; font-size: 52px; line-height: 1.05; }
</style>
<script>
(() => {
  const {MODES, makeStage, placeCam, makeRunner, poseRunner, world, toScreen, dashLine, setLine, phaseAt, ease, clamp01} = RL3D;
  const st = makeStage(document.getElementById('stage'), 1920, 1080);
  const A = makeRunner('#a8352a'), B = makeRunner(); st.scene.add(A.root, B.root);
  const XA = -1.05, XB = 1.05;
  const pA = dashLine('#c63d2f'), pB = dashLine('#1f6fd1'); st.scene.add(pA, pB);
  const gap = new THREE.Mesh(new THREE.BoxGeometry(1, .012, .06), new THREE.MeshBasicMaterial({ color: '#c63d2f', transparent: true })); st.scene.add(gap);
  const S0 = 3.2, S1 = 8.2, MA = MODES.over, MB = MODES.run;
  const tele = document.getElementById('tele'), $ = id => document.getElementById(id);
  function renderAt(t) {
    const ph = phaseAt(t, 1.4, S0, S1, .2), slow = clamp01(Math.min((t - S0 + .5) / .5, (S1 + .5 - t) / .5));
    poseRunner(A, ph, MA); poseRunner(B, ph, MB); A.root.position.x = XA; B.root.position.x = XB; A.root.updateMatrixWorld(true); B.root.updateMatrixWorld(true);
    st.tex.offset.x = (ph * 2.7 / 24 * 5) % 5;
    const k = ease(t / 3), yaw = 14 - 14 * k + 4 * ease((t - 8.4) / 2.6);
    st.target.set(0, .95, 0); placeCam(st, yaw, 8 - 2 * k, 7.4 - .6 * ease((t - 3) / 1.5), 0);
    const hA = world(A.legs[0].hip), hB = world(B.legs[0].hip), fA = world(A.legs[0].foot), fB = world(B.legs[0].foot);
    setLine(pA, hA, new THREE.Vector3(hA.x, .004, hA.z), slow); setLine(pB, hB, new THREE.Vector3(hB.x, .004, hB.z), slow);
    const d = Math.max(.001, fA.x - hA.x); gap.scale.x = d; gap.position.set(hA.x + d / 2, .01, hA.z + .05); gap.material.opacity = slow * clamp01((fA.x - hA.x) / .15);
    st.r.render(st.scene, st.cam);
    const head = o => world(o.torso).add(new THREE.Vector3(0, .95, 0));
    const la = toScreen(st, head(A)), lb = toScreen(st, head(B));
    $('lab-a').style.left = (la.x + 50) + 'px'; $('lab-a').style.top = (la.y + 30) + 'px';
    $('lab-b').style.left = (lb.x + 50) + 'px'; $('lab-b').style.top = (lb.y + 30) + 'px';
    let svg = '';
    [['co-a', fA, [-40, -170]], ['co-b', fB, [40, -170]]].forEach(([id, p3, o]) => { const p = toScreen(st, p3), x = p.x + o[0], y = p.y + o[1], el = $(id);
      el.style.left = (id === 'co-a' ? x - 420 : x) + 'px'; el.style.top = (y - 24) + 'px'; el.style.opacity = slow;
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
    .from('.badges .badge', { y: -30, opacity: 0, duration: .5, ease: 'power3.out' }, .4)
    .from('#lab-a, #lab-b', { y: -20, opacity: 0, duration: .5, stagger: .15, ease: 'power2.out' }, .9)
    .from('#cmp .col', { y: 60, opacity: 0, duration: .6, stagger: .15, ease: 'power3.out' }, 8.6)
    .to('#root', { opacity: 1, duration: .01 }, 10.99);
  window.__timelines['overstride'] = tl;
})();
</script>
</body>
</html>
"""
    return HEAD.format(title="Running Lab — Overstride vs landing under the hips") + body


import shutil
for k, html in [(k, mode_html(k)) for k in MODE] + [("overstride", over_html())]:
    d = HERE / k; d.mkdir(exist_ok=True)
    (d / "index.html").write_text(html)
    shutil.copy(HERE / "runner3d.js", d / "runner3d.js")
print("built", [k for k in MODE] + ["overstride"])
