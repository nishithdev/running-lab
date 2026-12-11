# Changelog

Running Lab uses [semantic versioning](https://semver.org): MAJOR.MINOR.PATCH. The version is in `VERSION`,
shown in the page footer, and reported by the Mac server at `/api/health`.

## 1.19.0 — 2026-12-11

### Changed
- The ghost shows the soft knee clearly. When knee at landing (or overstride) is flagged, the ghost's planted knee
  bends about 25° as the foot lands ahead of the hip and deepens to about 40° as the body passes over it, easing off as
  the foot pushes away (it was a flat 22° minimum, which differed from you by only about 8° under the hip; now about
  19°: 35° against your 14° on a 7-minute treadmill clip). The body sinks into the landing to make the bend. The same
  applies to the flat ghost on live replays.
- The 3D view writes the planted knee's bend beside each knee, yours in red and the ghost's in blue, and rings the
  ghost's knee; the note under it gives the same numbers ("Planted knee: you 14°, ghost 31°").

## 1.18.0 — 2026-12-11

### Fixed
- The 3D figure's feet hovered and its stride did not match the video. It was built from the pose model's separate 3D
  estimate, which bends the knees about 8° less than the video shows and, in about a third of frames, puts the wrong
  foot lowest; standing the figure on its lowest point (smoothed) then left the real planted foot in the air. The figure
  now follows the skeleton on the video for across and up/down (scaled to metres with your height) and takes only the
  depth from the 3D estimate. The floor stays at one height (where your feet land, over 3 s either side), and the foot
  that is on the belt in the video is eased fully onto it, so it touches; in flight the body rises with your bounce.
  On a 7-minute treadmill clip: the planted foot matches the video in 97% of frames (was 63%), sits 0.3 cm from the floor
  at the median (9 in 10 frames under 3.4 cm, was 7.6), and the knee bend is within ±1.4° of the video. Same for live
  replays. The ghost is built on the corrected figure.

## 1.17.0 — 2026-12-11

### Added
- Live session replays get "Your run in 3D" with the corrected ghost too, the same smooth view as the form check:
  smoothed over time with no lag, blended between video frames and drawn on every screen refresh. It sits beside
  a portrait video and under a landscape one. The ghost fixes what was flagged for that camera's view during the
  session, and its note measures the gaps in 3D (it replaces the flat note while the 3D view shows).
- The exact skeleton now also keeps the 3D body points (in centimetres, gzip, about 1 MB for 8 minutes), stored with
  the replay and deleted with it. A replay redone before this version needs Exact skeleton again to get its 3D view.

### Changed
- The 3D view is built by one shared function for the form check and replays.

## 1.16.0 — 2026-12-11

### Changed
- "Your run in 3D" sits beside the video when the video is portrait (or the column is wide), at the same height;
  landscape videos keep it underneath. The 3D camera steps back in the tall view so the whole body fits.
- Smoother 3D figure and ghost: the whole track is smoothed once over time with no lag (the video is already
  recorded, so frames on both sides of a moment are used; never across a gap in tracking), which cuts frame-to-frame
  jitter about four times. The ghost's corrections are smoothed too, so it glides instead of snapping when a foot lands.
- The 3D view is drawn on every screen refresh, blending between video frames, instead of once per video frame
  (15 times a second at half speed). The gap note updates about three times a second so it can be read.
- Where you are out of view, the 3D view shows an empty floor and says so, instead of a blank box.

## 1.15.0 — 2026-12-11

### Added
- Slow-motion videos in the form check. A new Video speed setting (Auto-detect, Normal, 2×, 4×, 8×) scales the
  video's times back to real time for cadence, steps, speed and step length. Auto-detect: when the steps come out
  under 75 a minute, too slow for any walk or run, the clip is scored at 2×, 4× and 8× and the smallest speed-up that
  gives a believable cadence (95–205) is used. The findings say when a clip was scored as slow motion.
- A saved analysis that looks like slow motion is re-scored from its saved poses when opened and saved again; the
  plan's form result is updated too when it came from that analysis. Changing Video speed re-scores what is on screen.

### Fixed
- Cadence could lock onto two strides instead of one when tracking was noisy, giving half the real cadence. It now
  takes the single stride when that repeats clearly too.
- A saved analysis on screen is no longer replaced by the latest form result when the store syncs.

## 1.14.0 — 2026-12-11

### Added
- "Soft knees: how to bend the knee more" in How to run: an animated side-by-side landing (straight leg far ahead
  with a jolt, versus a soft knee under the hip bending about 20°, with the knee angle shown live), what to do
  (shorter quicker steps, land under your hips, quiet feet, lean from the ankles) and how to check it.
- Four animated soft-knee drills: soft hops, pogo hops, A-skips and single-leg step-downs, each with sets and cues.
- Soft-knee drills in the 8-week plan: a warm-up before two runs every week that builds from 5 to 10 minutes
  (weeks 1–2, 3–4, 5–8), with the same animated drills and a link to the side-by-side landing. When your form check
  or last live session flagged a straight-knee landing or overstride, the plan says so.

## 1.13.0 — 2026-12-11

### Added
- Exact skeleton runs by itself after each live session: once the session video is saved, the Mac finds the pose
  on every frame in the background, so the replay is exact without pressing anything. It waits while any camera is
  running live cadence, so it never slows a run in progress, and runs one video at a time. `AUTO_RETRACK=0` turns
  it off. A replay opened while it runs shows the progress and reloads when it is done; the Exact skeleton button
  joins a run already going instead of starting a second one, and closing the page no longer stops it.

## 1.12.0 — 2026-12-11

### Added
- Corrected ghost on live session replays: the replay video shows a see-through blue figure of your own movement
  with the faults flagged during that session fixed (side view: overstride, knee at landing, foot strike, body lean;
  front or back view: hip drop, knee collapse, arm crossover). It uses the same fixes as "Your run in 3D", worked out
  on the saved skeleton scaled to metres with your height. Dashed lines join you to the ghost, the note under the
  controls names the biggest gap, and a Ghost checkbox turns it off. Works on existing replays, with or without video.

### Fixed
- Ghost, front or back view: knee collapse and arm crossover were corrected along the depth axis instead of across
  the body. The knee now moves back out onto the hip-to-foot line and hands back to their own side.
- Ghost note, front or back view: a sideways gap is now called "wider than" or "further in than" the ghost, and a
  forward one "ahead of" or "behind".

## 1.11.0 — 2026-12-11

### Added
- Corrected ghost in "Your run in 3D": a see-through blue copy of your own movement, frame by frame, with only the
  faults your form check flagged fixed, so the difference shows exactly what to change. Bone lengths stay yours.
  - Overstride: the landing foot comes back to about a tenth of a leg ahead of the hip; the body rides up a little so
    the knee keeps about 150° rather than folding.
  - Knee at landing: at least about 20° of bend while the foot is on the ground.
  - Foot strike: a heel-first landing is laid flatter, as on a midfoot landing.
  - Body lean: the upper body tilts to about 6° forward, keeping your own sway.
  - Hip drop, knee collapse and arm crossover (front or back view): hips level, knee over the hip-to-foot line,
    hands stop at your middle.
  - Cadence and bounce are rhythm, not pose, so the ghost does not show them; the note under the view says so.
- Lines join your foot, knee, hand and head to the ghost's, and the note names the biggest gap on the frame shown
  ("Right foot: 14 cm ahead of the ghost"). A checkbox turns the ghost off.

## 1.10.1 — 2026-12-10

### Added
- How to run has a walking speed table: 2–5 mph with km/h, pace per mile and per km, and how each speed feels.

## 1.10.0 — 2026-12-10

### Added
- Exact skeleton for saved live sessions. A live replay draws the skeleton recorded during the run, 15 times a second,
  so in slow motion it lags and jumps against the video. The replay now has an Exact skeleton button: the Mac finds
  the pose again on every frame of the saved video and replaces the replay's skeleton with it (the live one is kept
  in the replay data as `trackLive`). Works for any live session whose video is still kept.
- Replays now draw on each shown video frame (requestVideoFrameCallback) instead of on the display clock.

### Fixed
- The replay speed menu stretched across the controls and squeezed the position slider.

## 1.9.1 — 2026-12-10

### Fixed
- The skeleton in the form-check replay now matches the body on every frame, also in slow motion. The Mac engine
  used to find the pose on one frame per 1/30 s and only every other one of those, filling the rest in between, so on
  60 fps phone video more than half of what showed in slow motion was estimated (150 real poses for 359 frames in a
  test clip). It now finds the pose on every frame the video has, each keeping that frame's exact time, so the
  replay always draws the pose found on the frame on screen. Analysis takes about twice as long. Videos analysed
  before this keep their old poses until analysed again.

## 1.9.0 — 2026-12-10

### Added
- Foot strike detail, in side view, for live sessions and the video form check: the foot angle at touchdown
  (+ toes up / heel first, − toes down / forefoot first), each landing classed as heel (above 8°), midfoot or
  forefoot (below −1.6°), the share of each, the shin angle at touchdown, and how many heel landings reach ahead of
  the hips (the kind that matters). Live shows a Foot strike tile with the last 20 s and how the latest step landed;
  the session summary, Past live sessions and the form check results carry the full breakdown, and the foot diagram
  in How to run marks your own split. Two linked cameras take it from the side camera.

## 1.8.1 — 2026-12-10

### Fixed
- Stopping one camera now stops every linked camera. Before, the Mac forgot the linked run 2 minutes after it
  started, so on longer runs the other camera kept going. A stop now also reaches a camera that started on its own or
  joined late (while "Start and stop together" is ticked) and survives a Mac server restart mid-run.

## 1.8.0 — 2026-12-10

### Changed
- Two linked cameras now save one session instead of two. Each device sends its part under the same id (the shared
  start time) and the Mac combines them: cadence, steps and time from the camera that tracked longest; lean, speed,
  contact and flight from the side camera; left/right balance from the front or back camera; flagged cues from both.
  Each camera's own figures are kept inside the session, and each camera's replay gets its own button
  (Replay side / Replay front) in Past live sessions.

### Fixed
- A stalled request could stop a device from hearing the other camera's stop, leaving it running. The check now
  gives up after 2 seconds and tries again.

## 1.7.2 — 2026-12-10

### Changed
- Full screen shows both cameras when two are linked: this camera and the other one stacked at the same size, next
  to the readings.

### Fixed
- With two linked cameras, a tile filled from the other camera could be copied back and forth, repeating
  "· other camera" in its label. A camera now only borrows readings the other camera measured itself.

## 1.7.1 — 2026-12-10

### Fixed
- With a phone's camera already on, the Mac's Start camera button was disabled (the Mac was showing the phone's
  picture), so the Mac's camera could not be added. It now works: the Mac leaves the phone's picture, opens its own
  camera and links with the phone; turning it off goes back to showing the phone.

## 1.7.0 — 2026-12-10

### Two cameras at once
- Two devices with their cameras on through the same Mac (for example the laptop in front or behind, and a phone
  side-on) link automatically: each shows "Linked with …" and a "Start and stop together" option (on by default).
- Start run on either one asks the Mac for one start time; both count down to it on the Mac's clock and start
  together (within a few hundredths of a second in testing). Stop or cancel on either one ends both.
- Each device shows the other camera's picture and skeleton in a small panel. Tiles a view cannot measure (lean and
  speed need side-on) are filled from the other camera and labelled with it; form cues from both views are merged.
- Each device saves its own session and replay, marked "2 cameras" with the other device named, and the flagged cue
  times include both views.
- The Camera view setting is now kept per device (it was shared through your settings, so one device could switch
  the other's view).

## 1.6.0 — 2026-12-10

### Live form cues
- While you run, the Live cadence tab shows one plain-text cue for the most important form problem, in red (fix
  first) or amber (work on), with "+N more" when there are others, and "Form looks good" when there are none.
- Side view, measured at each landing (where the ankle is lowest, as the video form check does): overstriding,
  landing on a straight knee, heel-first while reaching, plus lean. Front or behind, over the last 8 seconds: hip
  drop, knees caving in, arms crossing, and left/right contact imbalance. Bounce in any view.
- A cue shows once the problem has lasted 5 seconds and clears 3 seconds after it stops, so it does not flicker.
- Noisy tracking gives no cue rather than a wrong one: side checks need the last 8 landings to agree and the leg on
  the ground to be clear; front checks need the hips square to the camera in most frames.
- How long each problem was flagged is saved with the session and shown in its summary; replay shows the cue at
  each moment; the Mac's view of a phone session shows it too.

## 1.5.0 — 2026-12-10

### Camera preview and countdown
- Start camera now opens a preview: the pose is tracked and drawn, the framing outline turns green or amber and says
  what to fix, but nothing is counted, recorded or saved yet.
- Start run begins a countdown (5 seconds by default; 10, 15 or none under "Countdown"), with a big number over the
  camera and a beep each second, so there is time to get on the treadmill. The session, recording and metronome
  start when it reaches zero. Cancel countdown goes back to the preview; Camera off closes it.
- A phone's preview and countdown also show on the Mac's Live cadence tab, so the camera can be lined up from there.
- The countdown choice is saved with your settings.

## 1.4.0 — 2026-12-10

### Treadmill speed calibration
- New "Treadmill speed" (mph, optional; can change mid-run). Speed and pace then come from the belt, step length is
  belt speed ÷ cadence, and "Add to my log" uses belt speed × time for distance.
- Side view: the belt speed and the feet's pixel speed while on the belt give the camera's real metres per pixel,
  which corrects bounce (it previously assumed a 50 cm torso; on a test clip the real scale gave about 20% more).
  The tile says "bounce · calibrated". The summary reports how far the camera-only speed estimate was from the belt.

### Foot strike detection
- Each foot's landing and lift-off is detected from its lowest point (heel or toe) against that foot's ground
  level, one threshold for both edges, changes held for 2 frames, crossing times interpolated between frames.
- Steps are counted landing by landing whenever the landings agree with the rhythm-based cadence (within 6%);
  otherwise cadence × time is used. The summary says what share was counted directly.
- New live tiles: ground contact time, flight time, left/right contact balance. Saved with the session, shown in
  the history (Contact column), replay and the Mac's view of a phone session.
- Replay rings each foot while it is on the ground (blue left, pink right).
- Accuracy: about ±15 ms at 30 frames a second. In side view the far foot is partly hidden, so left/right can
  occasionally be mixed up by the pose model.

## 1.3.0 — 2026-12-10

### Framing guide for live cadence
- The camera box shows an outline figure (side-on, or front-facing for the Front/From behind views) with head and
  feet lines, so the camera can be lined up before you start.
- With the camera on, the outline stays over the picture until running readings begin: green when you fit,
  amber with a hint otherwise (feet cut off, head cut off, too small, too close, off to one side).
- "Framing guide" setting: until I start running, always, or off.
- Fixed: the speed tile could ask for your height when it was already set.

## 1.2.0 — 2026-12-10

### Replay live sessions
- Every live session started from the Mac app (on the Mac or a phone) now records a replay: the camera video
  (about 1 Mbps), the skeleton 15 times a second and the readings every second.
- On Stop, the replay goes to the Mac: video as a file in `engine/data/videos`, skeleton and readings in the
  database (`live_replays` table). The newest 20 replay videos are kept (`KEEP_LIVE_VIDEOS`); older replays keep
  the skeleton and readings.
- Past live sessions have a Replay button: video with the skeleton drawn on top, and cadence, target, bounce,
  lean, speed, steps and the cadence chart (with a playhead) following the video. Play, pause, seek, ½×/1×/2×.
- Sessions recorded before 1.2.0 have no replay.

## 1.1.2 — 2026-12-10

- Target cadence now accepts 100–220 steps per minute (it was 130–200, and anything outside silently became 170,
  on the phone and the Mac). An out-of-range value now shows a message instead.
- Live readings down to 90 steps per minute are shown, so walking cadence counts.

## 1.1.1 — 2026-12-10

- The Mac's live view now shows the phone's camera picture under the skeleton (small frames, about 5 a second,
  kept in memory only on the Mac and never saved).
- Phones: "Stop and save" sits next to the start button and the page scrolls to it; the camera box is shorter, so
  the readings fit on screen without full screen.

## 1.1.0 — 2026-12-10

### Live cadence from your phone
- Open the secure address the Mac shows (`https://<Mac's Wi-Fi address>:8767/#live`) on your phone and accept the
  one-time certificate warning; phone browsers only allow the camera on https. The Mac makes its own certificate
  and remakes it when its Wi-Fi address changes.
- Back or front camera on phones; portrait video is shown upright and unmirrored for the back camera.
- While a phone runs live cadence, the Mac's Live cadence tab shows it as it happens: cadence, bounce, lean, speed,
  steps, chart and the moving skeleton. Readings and pose points are sent 5 times a second. The finished session is saved to the Mac's database.
- Opening the plain Wi-Fi address on a phone now links to the secure one.

## 1.0.0 — 2026-12-10

First versioned release: everything built so far.

### Log and plan
- Log walks, jogs, treadmill, outdoor, long and tempo runs, with weekly distance bars, key figures, an easy-pace
  trend and an 8-week plan built from your recent distance and your latest form check.
- Miles throughout: distance in miles, pace per mile, speed in mph. CSV import and export (miles, or km when the
  header says so).

### Form check from video
- Pose model in the browser (WebCodecs decoding in parallel workers, crop to the runner, adaptive sampling), or
  the optional Mac engine (3 GPU + 2 CPU processes, about 3× faster), which reads phone videos upright.
- Whole video analysed by default with percentage progress for every stage; the running part is found from the
  processed frames, and set-up and cool-down are shown but not scored.
- Metrics: cadence, overstride, knee angle at landing, heel strike, body lean, bounce, steps, and — with your
  height — speed, pace and step length (side view).
- Replay with overlay, fault clips, 3D figure synced with the replay; works on phones.
- Processing details for every upload (upload and processing speed, video info, engine, metrics) with history
  and CSV download.
- Saved analyses: open any analysis on any device without processing it again; the newest 5 videos are kept.

### Live cadence
- Laptop camera, pose tracked on every frame; cadence from the last 8 s, shown large with on-target colours.
- Metronome at your target cadence: always, only while below target, or off.
- Steps, bounce, body lean and speed/pace live; Camera view "Auto" detects when you are side-on.
- Session chart, summary, history and one-tap add to the log.

### Data
- Everything is stored in a SQLite database on the Mac (`engine/data/runninglab.db`); browsers keep no copy.
  Phone and Mac share the same data; older browser and JSON data are moved in automatically.
- The data API only answers this Mac and devices on your home network.

### Running it
- `run-local.command` serves the app on the Mac and the home Wi-Fi; `setup-mac-engine.command` installs the
  Mac engine once. Pages always pick up updates on the next load.
