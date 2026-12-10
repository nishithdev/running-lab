// Running Lab pose worker: one PoseLandmarker per thread. Receives ImageBitmaps, returns landmarks.
let lm = null;
self.onmessage = async (e) => {
  const m = e.data;
  if (m.type === 'init') {
    try {
      const { FilesetResolver, PoseLandmarker } = await import(m.base + 'vision_bundle.mjs');
      const fs = await FilesetResolver.forVisionTasks(m.base + 'wasm');
      const opts = (d) => ({ baseOptions: { modelAssetBuffer: m.buf, delegate: d }, runningMode: 'IMAGE', numPoses: 1, minPoseDetectionConfidence: .5, minPosePresenceConfidence: .5 });
      let delegate = m.delegate || 'GPU';
      try { lm = await PoseLandmarker.createFromOptions(fs, opts(delegate)); } catch { delegate = 'CPU'; lm = await PoseLandmarker.createFromOptions(fs, opts('CPU')); }
      self.postMessage({ type: 'ready', delegate });
    } catch (err) { self.postMessage({ type: 'error', msg: String(err && err.message || err) }); }
    return;
  }
  if (m.type === 'frame') {
    const t0 = performance.now();
    let pose = null, w = null;
    try { const r = lm.detect(m.bmp); pose = r.landmarks?.[0] || null; w = r.worldLandmarks?.[0] || null; } catch {}
    m.bmp.close();
    self.postMessage({ type: 'res', id: m.id, t: m.t, lm: pose, w, ms: performance.now() - t0 });
  }
};

// ---- direct decoding: this worker reads its own slice of the file and decodes it (no playback) ----
// Adaptive sampling: detect every 2nd frame on a 30 fps grid, and every frame while a foot is coming down to land.
self.addEventListener('message', async (e) => {
  const m = e.data; if (m.type !== 'decode') return;
  const { job, file, cfg, rot, dispW, dispH, S, a, b, crop, outMax, adaptive } = m;
  const grid = 1 / 30, c = crop || { x: 0, y: 0, w: dispW, h: dispH }, sc = Math.min(1, outMax / Math.max(c.w, c.h));
  const cv = new OffscreenCanvas(Math.round(c.w * sc), Math.round(c.h * sc)), ctx = cv.getContext('2d');
  let lastSlot = -1, lastT = -1, dense = true, detected = 0, decoded = 0, ms = 0, err = null;
  const ground = [[], []], prevY = [null, null];
  function draw(frame) {
    ctx.setTransform(sc, 0, 0, sc, -c.x * sc, -c.y * sc);
    if (rot === 90) { ctx.translate(dispW, 0); ctx.rotate(Math.PI / 2); ctx.drawImage(frame, 0, 0, dispH, dispW); }
    else if (rot === 180) { ctx.translate(dispW, dispH); ctx.rotate(Math.PI); ctx.drawImage(frame, 0, 0, dispW, dispH); }
    else if (rot === 270) { ctx.translate(0, dispH); ctx.rotate(-Math.PI / 2); ctx.drawImage(frame, 0, 0, dispH, dispW); }
    else ctx.drawImage(frame, 0, 0, dispW, dispH);
  }
  function onFrame(frame) {
    decoded++; const t = frame.timestamp / 1e6;
    if (t < a - 1e-4 || t >= b) { frame.close(); return; }
    // one frame per 1/30 s slot; a frame at least 3/4 slot after the last kept one always counts (avoids rounding drops)
    let slot = Math.round((t - a) / grid); if (slot <= lastSlot) { if (t - lastT >= grid * .75) slot = lastSlot + 1; else { frame.close(); return; } }
    lastT = t;
    if (adaptive && slot % 2 === 1 && !dense) { lastSlot = slot; frame.close(); return; }
    lastSlot = slot; draw(frame); frame.close();
    const t0 = performance.now(); let pose = null, w = null; try { const r = lm.detect(cv); pose = r.landmarks?.[0] || null; w = r.worldLandmarks?.[0] || null; } catch {} ms += performance.now() - t0; detected++;
    if (pose) { pose = pose.map(p => ({ x: (c.x + p.x * c.w) / dispW, y: (c.y + p.y * c.h) / dispH, z: p.z, visibility: p.visibility }));
      // a foot is "about to land" if it is moving down and close to where that foot last touched the ground
      const legs = [[23, 27], [24, 28]].map(([h, an]) => Math.hypot((pose[h].x - pose[an].x) * dispW / dispH, pose[h].y - pose[an].y));
      dense = false;
      [27, 28].forEach((an, i) => { const y = pose[an].y, g = ground[i]; g.push(y); if (g.length > 45) g.shift();
        const gy = Math.max(...g), vy = prevY[i] == null ? 1 : y - prevY[i]; prevY[i] = y;
        if (vy >= 0 && y > gy - .2 * legs[i]) dense = true; });
    } else dense = true;
    self.postMessage({ type: 'res', job, t, lm: pose, w, ms: 0 });
  }
  try {
    const dec = new VideoDecoder({ output: onFrame, error: (x) => { err = String(x && x.message || x); } });
    dec.configure({ codec: cfg.codec, description: cfg.description, codedWidth: cfg.codedWidth, codedHeight: cfg.codedHeight });
    const n = S.offset.length; let i = 0;
    while (i < n && !err) { // read the file in blocks of up to 8 MB of consecutive samples
      let j = i, lo = S.offset[i], hi = S.offset[i] + S.size[i];
      while (j + 1 < n && S.offset[j + 1] >= lo && S.offset[j + 1] + S.size[j + 1] - lo < 8e6) { j++; hi = Math.max(hi, S.offset[j] + S.size[j]); }
      const buf = new Uint8Array(await file.slice(lo, hi).arrayBuffer());
      for (let k = i; k <= j && !err; k++) {
        while (dec.decodeQueueSize > 6) await new Promise(r => setTimeout(r, 1));
        dec.decode(new EncodedVideoChunk({ type: S.key[k] ? 'key' : 'delta', timestamp: Math.round(S.time[k] * 1e6), data: buf.subarray(S.offset[k] - lo, S.offset[k] - lo + S.size[k]) }));
      }
      i = j + 1;
    }
    if (!err) await dec.flush();
    dec.close();
  } catch (x) { err = String(x && x.message || x); }
  self.postMessage({ type: 'done', job, decoded, detected, ms, err });
});
