// Running Lab: minimal MP4/MOV reader. Reads only the 'moov' index (not the video data) and returns
// the video track's codec config and sample table, so workers can decode any time range directly.
(function () {
  const td = new TextDecoder();
  async function readBytes(file, a, b) { return new DataView(await file.slice(a, b).arrayBuffer()); }
  async function findTop(file, type) {
    let off = 0; const end = file.size;
    while (off + 8 <= end) {
      const dv = await readBytes(file, off, Math.min(end, off + 16));
      let size = dv.getUint32(0), hdr = 8; const t = td.decode(new Uint8Array(dv.buffer, 4, 4));
      if (size === 1) { size = Number(dv.getBigUint64(8)); hdr = 16; } else if (size === 0) size = end - off;
      if (size < 8) return null;
      if (t === type) return { off, size, hdr };
      off += size;
    }
    return null;
  }
  function boxes(dv, start, end) { // iterate child boxes
    const out = []; let o = start;
    while (o + 8 <= end) { let size = dv.getUint32(o), hdr = 8; const type = td.decode(new Uint8Array(dv.buffer, dv.byteOffset + o + 4, 4));
      if (size === 1) { size = Number(dv.getBigUint64(o + 8)); hdr = 16; } else if (size === 0) size = end - o;
      if (size < 8) break; out.push({ type, start: o + hdr, end: o + size, box: o }); o += size; }
    return out;
  }
  const child = (dv, b, type) => boxes(dv, b.start, b.end).find(x => x.type === type);
  const path = (dv, b, ...types) => { for (const t of types) { b = b && child(dv, b, t); } return b; };
  const hex = (n) => n.toString(16).padStart(2, '0');
  function hevcCodec(c) { // ISO/IEC 14496-15 codec string from hvcC
    const b1 = c[1], space = ['', 'A', 'B', 'C'][b1 >> 6], tier = (b1 >> 5) & 1 ? 'H' : 'L', prof = b1 & 31;
    let compat = (c[2] << 24 | c[3] << 16 | c[4] << 8 | c[5]) >>> 0, rev = 0; for (let i = 0; i < 32; i++) { rev = (rev << 1) | (compat & 1); compat >>>= 1; }
    const level = c[12]; const cons = [c[6], c[7], c[8], c[9], c[10], c[11]]; while (cons.length && cons[cons.length - 1] === 0) cons.pop();
    return `hvc1.${space}${prof}.${(rev >>> 0).toString(16)}.${tier}${level}${cons.length ? '.' + cons.map(x => x.toString(16)).join('.') : ''}`;
  }
  async function demux(file) {
    const mv = await findTop(file, 'moov'); if (!mv) throw new Error('no moov');
    if (await findTop(file, 'moof')) throw new Error('fragmented mp4');
    const dv = await readBytes(file, mv.off, mv.off + mv.size), root = { start: mv.hdr, end: mv.size };
    for (const trak of boxes(dv, root.start, root.end).filter(b => b.type === 'trak')) {
      const hdlr = path(dv, trak, 'mdia', 'hdlr'); if (!hdlr || td.decode(new Uint8Array(dv.buffer, hdlr.start + 8, 4)) !== 'vide') continue;
      const mdhd = path(dv, trak, 'mdia', 'mdhd'), v = dv.getUint8(mdhd.start), ts = dv.getUint32(mdhd.start + (v ? 20 : 12));
      const tkhd = child(dv, trak, 'tkhd'), tv = dv.getUint8(tkhd.start), mo = tkhd.start + (tv ? 52 : 40);
      const ma = dv.getInt32(mo) / 65536, mb = dv.getInt32(mo + 4) / 65536; const rot = ((Math.round(Math.atan2(mb, ma) * 180 / Math.PI) % 360) + 360) % 360;
      let mediaStart = 0; const elst = path(dv, trak, 'edts', 'elst');
      if (elst) { const ev = dv.getUint8(elst.start), n = dv.getUint32(elst.start + 4); let o = elst.start + 8;
        for (let i = 0; i < n; i++) { const dur = ev ? Number(dv.getBigUint64(o)) : dv.getUint32(o), mt = ev ? Number(dv.getBigInt64(o + 8)) : dv.getInt32(o + 4); o += ev ? 20 : 12; if (mt >= 0) { mediaStart = mt; break; } } }
      const stbl = path(dv, trak, 'mdia', 'minf', 'stbl'), stsd = child(dv, stbl, 'stsd'); const entry = boxes(dv, stsd.start + 8, stsd.end)[0];
      const fourcc = entry.type, ent = { start: entry.start + 78, end: entry.end }; const cw = dv.getUint16(entry.start + 24), ch = dv.getUint16(entry.start + 26);
      let codec, desc; const cfg = boxes(dv, ent.start, ent.end);
      const avcC = cfg.find(b => b.type === 'avcC'), hvcC = cfg.find(b => b.type === 'hvcC');
      if (avcC) { desc = new Uint8Array(dv.buffer.slice(avcC.start, avcC.end)); codec = `avc1.${hex(desc[1])}${hex(desc[2])}${hex(desc[3])}`; }
      else if (hvcC) { desc = new Uint8Array(dv.buffer.slice(hvcC.start, hvcC.end)); codec = hevcCodec(desc); if (fourcc === 'hev1') codec = codec.replace('hvc1', 'hev1'); }
      else throw new Error('codec ' + fourcc);
      // sample table
      const get = t => child(dv, stbl, t);
      const stsz = get('stsz'), fixed = dv.getUint32(stsz.start + 4), count = dv.getUint32(stsz.start + 8);
      const size = new Uint32Array(count); for (let i = 0; i < count; i++) size[i] = fixed || dv.getUint32(stsz.start + 12 + i * 4);
      const co = get('stco') || get('co64'), big = co.type === 'co64', nch = dv.getUint32(co.start + 4), chunkOff = new Float64Array(nch);
      for (let i = 0; i < nch; i++) chunkOff[i] = big ? Number(dv.getBigUint64(co.start + 8 + i * 8)) : dv.getUint32(co.start + 8 + i * 4);
      const stsc = get('stsc'), nsc = dv.getUint32(stsc.start + 4), sc = []; for (let i = 0; i < nsc; i++) { const o = stsc.start + 8 + i * 12; sc.push([dv.getUint32(o), dv.getUint32(o + 4)]); }
      const offset = new Float64Array(count); let s = 0;
      for (let i = 0; i < nsc; i++) { const first = sc[i][0] - 1, last = i + 1 < nsc ? sc[i + 1][0] - 1 : nch, per = sc[i][1];
        for (let c = first; c < last && s < count; c++) { let o = chunkOff[c]; for (let k = 0; k < per && s < count; k++) { offset[s] = o; o += size[s]; s++; } } }
      const dts = new Float64Array(count), stts = get('stts'), nst = dv.getUint32(stts.start + 4); s = 0; let d = 0;
      for (let i = 0; i < nst; i++) { const n = dv.getUint32(stts.start + 8 + i * 8), delta = dv.getUint32(stts.start + 12 + i * 8); for (let k = 0; k < n && s < count; k++) { dts[s++] = d; d += delta; } }
      const cts = Float64Array.from(dts), ctts = get('ctts');
      if (ctts) { const cv = dv.getUint8(ctts.start), n = dv.getUint32(ctts.start + 4); s = 0;
        for (let i = 0; i < n; i++) { const c = dv.getUint32(ctts.start + 8 + i * 8), o = cv ? dv.getInt32(ctts.start + 12 + i * 8) : dv.getUint32(ctts.start + 12 + i * 8); for (let k = 0; k < c && s < count; k++) cts[s++] += o; } }
      const key = new Uint8Array(count), stss = get('stss');
      if (stss) { const n = dv.getUint32(stss.start + 4); for (let i = 0; i < n; i++) key[dv.getUint32(stss.start + 8 + i * 4) - 1] = 1; } else key.fill(1);
      const time = new Float64Array(count); for (let i = 0; i < count; i++) time[i] = (cts[i] - mediaStart) / ts;
      return { codec, description: desc, codedWidth: cw, codedHeight: ch, rotation: rot, count, offset, size, time, key };
    }
    throw new Error('no video track');
  }
  // which samples a worker must feed to decode [a,b]: from the keyframe before a, in decode order, until every frame with time < b is out
  function range(T, a, b) {
    let first = 0; for (let i = 0; i < T.count; i++) if (T.key[i] && T.time[i] <= a + 1e-3) first = i;
    let last = first; for (let i = first; i < T.count; i++) if (T.time[i] < b) last = i;
    return { first, last: Math.min(T.count - 1, last + 8) }; // +8: B-frame reorder margin
  }
  window.MP4D = { demux, range };
})();
