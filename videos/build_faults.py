"""Generates fault-vs-fix HyperFrames compositions (one project folder per fault). Run: python3 build_faults.py"""
import pathlib, shutil, html

HERE = pathlib.Path(__file__).parent
HEAD = (HERE / "build.py").read_text().split('HEAD = """', 1)[1].split("\"\"\"", 1)[0]

VIEW = {"side": "SIDE VIEW", "back": "VIEW FROM BEHIND", "front": "FRONT VIEW"}
F = {
  "knee": ("side", "Knee on landing", "Locked knee", "Soft knee",
           "Leg nearly straight at contact", "Knee bent ~160° at contact",
           ("STRAIGHT KNEE", "Shock goes straight up", "A straight leg can't absorb the landing; the knee and shin take it."),
           ("SOFT KNEE", "Knee absorbs it", "Land with a bent knee under you. Fix: shorter steps, quiet feet.")),
  "heel": ("side", "Heel striking far ahead", "Heavy heel strike", "Midfoot under hips",
           "Toes up, heel slams down", "Foot lands flatter, under you",
           ("HEEL FIRST, FAR AHEAD", "Braking jolt each step", "Landing hard on the heel ahead of the body loads shin and knee."),
           ("FOOT UNDER YOU", "Lighter landing", "A little heel contact is fine if the foot is under you. Fix: quicker steps.")),
  "lean": ("side", "Lean from the ankles", "Bent at the waist", "Tall, leaning from ankles",
           "Chest folds, hips sit back", "One straight line, ankle to head",
           ("FOLDED AT THE WAIST", "Tight hips, short push", "Folding forward closes the hips and strains the lower back."),
           ("TALL AND TIPPED", "Gravity helps you", "Lean 5–10° as one line from the ankles. Fix: run tall, eyes ahead.")),
  "cadence": ("side", "Steps per minute", "~150 spm · long steps", "~175 spm · quick steps",
              "Each step reaches further", "Shorter, lighter steps",
              ("LOW CADENCE", "More impact per step", "Long slow steps usually mean reaching ahead and landing harder."),
              ("HIGHER CADENCE", "Spreads the load", "Add 5% cadence at the same pace. A metronome app helps.")),
  "bounce": ("side", "Too much bounce", "Too much up-down", "Smooth and level",
             "Head rises and drops ~10 cm", "Head stays nearly level",
             ("BIG BOUNCE", "Energy goes up, not forward", "Big vertical travel costs effort and makes every landing harder."),
             ("LOW BOUNCE", "Push back, not up", "Aim for 6–8 cm. Fix: quicker cadence, drive back from the hip.")),
  "drop": ("back", "Hip drop", "Hip drops", "Hips stay level",
           "Opposite hip sags each step", "Pelvis stays level",
           ("HIP DROP", "Weak hip, tired knee", "A sagging hip is linked to IT-band and knee pain."),
           ("LEVEL HIPS", "Strong stance hip", "Fix: side planks, clamshells, single-leg squats 2–3× a week.")),
  "valgus": ("back", "Knee collapse", "Knee caves in", "Knee over the foot",
             "Knee falls inside the foot", "Hip, knee and foot in line",
             ("KNEE CAVING IN", "Twists the knee", "Knee falling inward strains the inside of the knee and kneecap."),
             ("STACKED LEG", "Straight line of force", "Fix: glute strength, single-leg squats, mirror drills.")),
  "cross": ("front", "Arms crossing over", "Arms cross the body", "Arms swing front to back",
            "Hands swing past the midline", "Hands stay either side",
            ("CROSSOVER", "Twists the torso", "Arms swinging across rotate the upper body and waste energy."),
            ("FORWARD-BACK", "Elbows drive back", "Fix: relaxed shoulders, elbows ~90°, hands brush the hip pocket.")),
}

def page(key):
    view, title, la, lb, ca, cb, ka, kb = F[key]; e = html.escape
    body = f"""<div id="root" data-composition-id="{key}" data-width="1920" data-height="1080" data-duration="10">
  <div id="bg" class="clip" data-start="0" data-duration="10" data-track-index="0"><canvas id="stage" width="1920" height="1080"></canvas></div>
  <div id="ui" class="clip" data-start="0" data-duration="10" data-track-index="1">
    <svg id="tele" viewBox="0 0 1920 1080"></svg>
    <div class="callout red" id="lab-a">{e(la)}</div>
    <div class="callout blue" id="lab-b">{e(lb)}</div>
    <div class="callout red" id="co-a">{e(ca)}</div>
    <div class="callout blue" id="co-b">{e(cb)}</div>
    <header class="top" id="top">
      <div class="meta mono" style="max-width:820px;gap:48px"><span>RUNNING LAB · FORM FAULT</span><b>{VIEW[view]}</b></div>
      <h1 id="h1" style="font-size:120px">{e(title)}</h1>
      <div class="rule" id="rule"></div>
    </header>
    <div class="badges"><span class="badge" id="speed">Real time 1×</span></div>
    <div class="cmp" id="cmp">
      <div class="col a"><span class="mono k">{e(ka[0])}</span><b>{e(ka[1])}</b><span>{e(ka[2])}</span></div>
      <div class="col b"><span class="mono k">{e(kb[0])}</span><b>{e(kb[1])}</b><span>{e(kb[2])}</span></div>
    </div>
    <div class="reg" style="right:24px;top:24px;border-width:3px 3px 0 0"></div>
    <div class="reg" style="left:24px;bottom:24px;border-width:0 0 3px 3px"></div>
  </div>
</div>
<style>
  .top {{ position: absolute; left: 88px; top: 72px; display: flex; flex-direction: column; gap: 18px; }}
  .cmp {{ position: absolute; left: 88px; right: 88px; bottom: 64px; display: grid; grid-template-columns: 1fr 1fr; gap: 24px; }}
  .cmp .col {{ background: rgba(255,255,255,.95); border: 3px solid #151314; border-radius: 10px; padding: 26px 32px; display: flex; flex-direction: column; gap: 8px; font-size: 28px; line-height: 1.3; }}
  .cmp .col.a {{ border-left: 14px solid #c63d2f; }} .cmp .col.b {{ border-left: 14px solid #1f6fd1; }}
  .cmp .k {{ font-size: 22px; color: #6b6563; }} .cmp b {{ font-family: Oswald, sans-serif; font-size: 52px; line-height: 1.05; }}
</style>
<script>window.FAULT_ID = "{key}";</script>
<script src="faults.js"></script>
</body>
</html>
"""
    return HEAD.format(title=f"Running Lab — {title}") + body

if __name__ == "__main__":
    for k in F:
        d = HERE / k; d.mkdir(exist_ok=True)
        (d / "index.html").write_text(page(k))
        for js in ("runner3d.js", "faults.js"): shutil.copy(HERE / js, d / js)
    print("built", list(F))
