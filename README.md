# Running Lab

A running-progress dashboard and in-browser form analyser. Log walks, jogs, treadmill and outdoor runs,
upload a side-on video of yourself running, and get findings, a plan, and 3D form clips showing how to fix them.

Videos are analysed on your own device; nothing is uploaded to the internet.

![Running Lab dashboard: weekly mileage, pace trend and session log](docs/images/dashboard.png)

## What it does

**Live cadence while you run.** Point a laptop or phone camera at yourself on the treadmill. It tracks your pose
and shows steps per minute against your target, with bounce, body lean, speed, ground contact time, flight time and
left/right balance. A phone's session shows live on the Mac and is saved there with a replay.

![Live cadence demo: a phone session shown live on the Mac, with the tracked skeleton](docs/images/live.gif)

Each session is saved with its readings, so you can compare runs:

![Live cadence: steps per minute, form tiles and past sessions](docs/images/live.png)

**Form check from a video.** Upload a side-on clip. It measures cadence, bounce, knee angle at landing, lean,
overstride and foot strike, says what to work on, and shows a 3D clip of the fault next to the fix. "Your run in 3D" (on form checks and live replays), beside the video and smoothed to play fluidly, adds a see-through corrected ghost: your own movement with only the flagged faults fixed. Slow-motion clips (120 or 240 fps) are spotted and scored in real time.

![Form check findings with 3D fault-vs-fix clips](docs/images/form.png)

**A training plan built from both.** Eight weeks based on your recent mileage and your form check, with heart-rate
zones and form drills, including a soft-knee warm-up that builds over the eight weeks. How to run shows an animated
straight-leg versus soft-knee landing and the drills that teach it.

![Eight-week plan](docs/images/plan.png)

*Screenshots use made-up demo data; the runner in the live view and GIF is a generated stick figure.*

## Run it on a Mac

```bash
./run-local.command
```

This serves `app/` on port 8766 and opens it. Your phone can use it too, on the same Wi-Fi, at the address it prints.

### Optional: Mac engine (about 3x faster form checks)

```bash
./setup-mac-engine.command
```

One-time install (Python 3.9 to 3.12, about 600 MB) of MediaPipe and OpenCV into `engine/.venv`. After that,
`run-local.command` starts `engine/server.py`, which tracks the pose on the Mac's GPU. The page shows a
"Use this Mac's engine" option; the video goes only to this Mac and is deleted when the server stops.
It runs 3 GPU and 2 CPU processes (change with `ENGINE_GPU_PROCS` / `ENGINE_CPU_PROCS`), and like the browser it
checks every 2nd frame except around foot landings, filling the frames in between.

### Live cadence

The **Live cadence** tab uses the computer's camera to count your steps while you run: a large live
steps-per-minute figure (blue on target, amber/red below), a chart of the session, and a metronome at your
target (always, only while you are below it, or off). A steps count, and bounce from any view; with Camera view on Auto it notices when you are side-on and adds body lean and speed/pace/step
length (with your height set) need the side view. Works from the front, side or behind as long as hips and
feet are visible. Nothing is recorded; each session's summary (average, time on target, first vs last third) is
saved and shared like the rest of your data, and can be added to the log. The camera needs the page opened on
the computer itself (`http://localhost:8766`) or over https; phones on the Wi-Fi address can't use it.

Start camera opens a preview first: your skeleton is drawn and the outline turns green when you are framed
well, and nothing is counted yet. Start run then counts down (5 seconds by default, with a beep each second)
so you can get on the treadmill before the session starts.

While you run, a text cue names the most important form problem and how to fix it ("Foot landing ahead of you:
land under your hips"). Side view checks overstride, straight-knee landings and lean at each landing; front or
behind checks hip drop, knees caving in and arm crossover. A cue appears after 5 seconds and clears once fixed;
unclear tracking gives no cue. The summary says how long each problem was flagged.

**Two cameras.** Open the Live cadence tab on two devices (say the laptop in front of the treadmill and the phone
side-on) and press Start camera on both: they link through the Mac. Start run on either one starts both after one
shared countdown, and stopping either stops both. Each shows the other camera in a small panel, fills in readings
its own view can't see (lean and speed from the side camera), and merges the form cues from both views. Full
screen shows both cameras. The run is saved as one session combining both views, with a replay for each camera.

### Speed and pace from your height

With your height set (Form video or Live cadence tab), side-view checks estimate running speed, pace and step
length (mph, min/mile, inches): while a foot is on the ground it moves backwards relative to the hips at running speed (on a treadmill
it travels with the belt), and leg length (about 0.49 × height) turns pixels into metres. Measured in 8-second
chunks and the middle value is used, so belt ramp-up and drift don't skew it. Expect about ±10%.

### Live cadence on your phone, shown on the Mac

Phone browsers only allow the camera on a secure (https) address, so the server also listens on
`https://<Mac's Wi-Fi address>:8767` (it prints the address at start, `HTTPS_PORT` to change). The certificate is
made by your Mac with `openssl` and kept in `engine/data/tls`; the phone warns once that it does not recognise it:
choose to continue (Safari: Show Details, visit this website). Pose tracking runs on the phone. It sends the readings,
pose points and small camera frames to the Mac (kept in memory, never saved), whose Live cadence tab shows the
session live; when you stop, the session is
saved to the Mac's database.

### Treadmill speed and foot strikes

Enter the treadmill's speed on the Live cadence tab for exact speed, pace, step length and distance; in side view
it also calibrates the camera's scale, which makes bounce in cm more accurate. Each foot's landing and lift-off is
detected from the video, giving an exact step count, ground contact time, flight time and left/right balance.

### Replaying live sessions

Each live session records its camera video, skeleton and readings. When you stop, they are saved on the Mac
(video in `engine/data/videos`, the rest in the database), and Past live sessions shows a Replay button that plays
the video with the skeleton and the readings as they were. The newest 20 replay videos are kept
(`KEEP_LIVE_VIDEOS` to change). Deleting a session deletes its replay.
The skeleton saved during the run is recorded 15 times a second. Once the session video is saved, the Mac finds the
pose again on every frame of it in the background (Exact skeleton; it waits while live cadence is running, and
`AUTO_RETRACK=0` turns it off), so the skeleton matches the video in slow motion too. Older replays have an Exact
skeleton button that does the same.
A see-through blue ghost on the replay shows your own movement with the faults flagged during that session fixed
(the same fixes as "Your run in 3D"); a Ghost checkbox turns it off.

### Your data: a database on the Mac

When the page is opened from `run-local.command` (on the Mac, or on your phone over Wi-Fi), everything is stored
in one SQLite database on the Mac, `engine/data/runninglab.db`, and nothing is kept in the browser:

| Table | What |
|---|---|
| `runs` | logged sessions (distance stored in km, shown in miles) |
| `form_results` | latest form-check result |
| `processing_stats` | upload/processing speed, video info and metrics for every analysis |
| `live_sessions` | live cadence sessions: time, steps, cadence, bounce, lean, speed |
| `live_replays` | skeleton and per-second readings for replaying a live session (video is a file) |
| `settings` | height, cadence target, live camera view |
| `analyses` | saved analyses (summary and frames); their videos are files in `engine/data/videos` |

Every device sees the same data. The newest 5 videos are kept (`KEEP_VIDEOS` to change); older analyses keep
their results. The data API only answers this Mac and devices on your home network. Older versions kept data in
the browser and in JSON files; it is moved into the database automatically the first time. Open the database with
any SQLite tool, for example `sqlite3 engine/data/runninglab.db`. Back it up by copying the `engine/data` folder.
The claude.ai link keeps its own separate storage.

## How the form check works

- **Finds the run:** a quick scan skips set-up and cool-down (for example getting a treadmill up to pace).
- **No separate scan in whole-video mode:** the running part is found from the processed frames. Results are remembered per video for the page session, so re-analysing the same file, or tapping the strip after a whole-video run, is instant.
- **Whole video by default:** every frame from start to end is processed, with a percentage for each stage (model download, upload to the Mac, finding the run, processing).
  Scores come from the running part only, so set-up and cool-down don't skew them, and the run is split into thirds to show how form changes as you tire.
  "Running part only" and "Quick: 3 x 20 s samples" are also available.
- **Fast in the browser:** workers decode the MP4/MOV directly with WebCodecs (`app/mp4demux.js`, `app/pose-worker.js`),
  crop to the runner, and run MediaPipe Pose on several threads (GPU + CPU). Falls back to playback capture where unsupported.
- **Processing details:** after each upload a panel shows file size, length, resolution, frame rate, codec, rotation and bitrate;
  the engine and device used; model download and upload speed (MB/s); scan and processing time and speed (frames/s, x real time);
  frames analysed, run through the model and tracked; the crop and the running part found; and the form metrics. The last 50
  uploads are kept on the device (localStorage `runlab.stats`) and can be downloaded as CSV.
- **Metrics:** cadence, vertical oscillation, lean, overstride, knee bend at landing, heel strike, hip drop, knee valgus, arm crossover.

## Layout

- `app/`: the web app (`index.html`), MediaPipe bundle and model in `app/mp/`, form clips in `app/clips/`, fonts and three.js in `app/vendor/`.
- `engine/server.py`: local server plus the optional Mac engine.
- `videos/`: HyperFrames sources for the 3D form clips (`build.py`, `build_faults.py`, `runner3d.js`, `faults.js`).
