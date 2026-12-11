/* OfferSeal's QR code maker, so the sign page draws codes in the browser and never sends the link anywhere.
   Byte mode, error correction level M, versions 1-40, following ISO/IEC 18004. Written for this project;
   tests/test_roadmap.py checks every module against segno, the library the server uses. */
(() => {
  "use strict";
  // Level M, per version 1-40: error correction codewords in each block, and how many blocks.
  const EC_PER_BLOCK = [0, 10, 16, 26, 18, 24, 16, 18, 22, 22, 26, 30, 22, 22, 24, 24, 28, 28, 26, 26, 26, 26, 28,
    28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28];
  const BLOCKS = [0, 1, 1, 1, 2, 2, 4, 4, 4, 5, 5, 5, 8, 9, 9, 10, 10, 11, 13, 14, 16, 17, 17, 18, 20, 21, 23, 25, 26,
    28, 29, 31, 33, 35, 37, 38, 40, 43, 45, 47, 49];

  const alignments = (v) => {
    if (v === 1) return [];
    const n = Math.floor(v / 7) + 2, size = v * 4 + 17;
    const step = v === 32 ? 26 : Math.ceil((v * 4 + 4) / (n * 2 - 2)) * 2;
    const out = [6];
    for (let pos = size - 7; out.length < n; pos -= step) out.splice(1, 0, pos);
    return out;
  };
  const codewords = (v) => {  // all codewords the version holds, data and error correction
    let modules = (16 * v + 128) * v + 64;
    if (v >= 2) {
      const n = Math.floor(v / 7) + 2;
      modules -= (25 * n - 10) * n - 55;
      if (v >= 7) modules -= 36;
    }
    return Math.floor(modules / 8);
  };
  const dataCodewords = (v) => codewords(v) - EC_PER_BLOCK[v] * BLOCKS[v];

  // Reed-Solomon over GF(256) with the polynomial x^8 + x^4 + x^3 + x^2 + 1.
  const EXP = new Uint8Array(512), LOG = new Uint8Array(256);
  for (let i = 0, x = 1; i < 255; i++) {
    EXP[i] = x;
    LOG[x] = i;
    x <<= 1;
    if (x & 0x100) x ^= 0x11d;
  }
  for (let i = 255; i < 512; i++) EXP[i] = EXP[i - 255];
  const mul = (a, b) => (a && b ? EXP[LOG[a] + LOG[b]] : 0);
  const generator = (degree) => {
    let g = [1];
    for (let i = 0; i < degree; i++) {
      const next = new Array(g.length + 1).fill(0);
      for (let j = 0; j < g.length; j++) {
        next[j] ^= g[j];
        next[j + 1] ^= mul(g[j], EXP[i]);
      }
      g = next;
    }
    return g.slice(1);
  };
  const remainder = (data, gen) => {
    const r = new Array(gen.length).fill(0);
    for (const byte of data) {
      const factor = byte ^ r.shift();
      r.push(0);
      for (let i = 0; i < gen.length; i++) r[i] ^= mul(gen[i], factor);
    }
    return r;
  };

  const bitsOf = (bytes, v) => {
    const bits = [];
    const put = (value, n) => { for (let i = n - 1; i >= 0; i--) bits.push((value >>> i) & 1); };
    put(4, 4);  // byte mode
    put(bytes.length, v <= 9 ? 8 : 16);
    for (const b of bytes) put(b, 8);
    const capacity = dataCodewords(v) * 8;
    put(0, Math.min(4, capacity - bits.length));
    put(0, (8 - (bits.length % 8)) % 8);
    const data = [];
    for (let i = 0; i < bits.length; i += 8) data.push(bits.slice(i, i + 8).reduce((a, b) => (a << 1) | b, 0));
    for (let pad = 0xec; data.length < dataCodewords(v); pad ^= 0xec ^ 0x11) data.push(pad);
    return data;
  };

  const interleave = (data, v) => {
    const blocks = BLOCKS[v], ec = EC_PER_BLOCK[v], total = codewords(v);
    const shortBlocks = blocks - (total % blocks), shortLength = Math.floor(total / blocks) - ec;
    const gen = generator(ec);
    const parts = [];
    for (let i = 0, at = 0; i < blocks; i++) {
      const length = shortLength + (i < shortBlocks ? 0 : 1);
      const d = data.slice(at, at + length);
      at += length;
      parts.push([d, remainder(d, gen)]);
    }
    const out = [];
    for (let i = 0; i <= shortLength; i++) for (const [d] of parts) if (i < d.length) out.push(d[i]);
    for (let i = 0; i < ec; i++) for (const [, e] of parts) out.push(e[i]);
    return out;
  };

  const MASKS = [
    (x, y) => (x + y) % 2 === 0,
    (x, y) => y % 2 === 0,
    (x, y) => x % 3 === 0,
    (x, y) => (x + y) % 3 === 0,
    (x, y) => (Math.floor(x / 3) + Math.floor(y / 2)) % 2 === 0,
    (x, y) => ((x * y) % 2) + ((x * y) % 3) === 0,
    (x, y) => (((x * y) % 2) + ((x * y) % 3)) % 2 === 0,
    (x, y) => (((x + y) % 2) + ((x * y) % 3)) % 2 === 0,
  ];

  const penalty = (m) => {
    const size = m.length;
    let score = 0, dark = 0;
    const line = (get) => {
      for (let a = 0; a < size; a++) {
        let run = 1;
        for (let b = 1; b <= size; b++) {
          if (b < size && get(a, b) === get(a, b - 1)) run++;
          else {
            if (run >= 5) score += run - 2;
            run = 1;
          }
        }
        for (let b = 0; b + 11 <= size; b++) {
          const s = Array.from({ length: 11 }, (_, k) => (get(a, b + k) ? 1 : 0)).join("");
          if (s === "10111010000" || s === "00001011101") score += 40;
        }
      }
    };
    line((y, x) => m[y][x]);
    line((x, y) => m[y][x]);
    for (let y = 0; y < size; y++) {
      for (let x = 0; x < size; x++) {
        if (m[y][x]) dark++;
        if (x < size - 1 && y < size - 1) {
          const c = m[y][x];
          if (c === m[y][x + 1] && c === m[y + 1][x] && c === m[y + 1][x + 1]) score += 3;
        }
      }
    }
    return score + Math.floor(Math.abs(dark * 20 - size * size * 10) / (size * size)) * 10;
  };

  // The finished code as rows of booleans (true = dark). `mask` picks a mask; left out, the best one is used.
  const matrix = (text, mask) => {
    const bytes = new TextEncoder().encode(text);
    let v = 1;
    while (v <= 40 && 4 + (v <= 9 ? 8 : 16) + bytes.length * 8 > dataCodewords(v) * 8) v++;
    if (v > 40) throw new Error("The details are too long for a QR code. Shorten the role or pay text.");
    const stream = interleave(bitsOf(bytes, v), v);
    const size = v * 4 + 17;
    const base = Array.from({ length: size }, () => new Array(size).fill(false));
    const fixed = Array.from({ length: size }, () => new Array(size).fill(false));
    const set = (m, x, y, dark) => { m[y][x] = dark; fixed[y][x] = true; };

    for (let i = 0; i < size; i++) {
      set(base, 6, i, i % 2 === 0);
      set(base, i, 6, i % 2 === 0);
    }
    for (const [cx, cy] of [[3, 3], [size - 4, 3], [3, size - 4]]) {
      for (let dy = -4; dy <= 4; dy++) {
        for (let dx = -4; dx <= 4; dx++) {
          const x = cx + dx, y = cy + dy, d = Math.max(Math.abs(dx), Math.abs(dy));
          if (x >= 0 && y >= 0 && x < size && y < size) set(base, x, y, d !== 2 && d !== 4);
        }
      }
    }
    const spots = alignments(v);
    for (const ay of spots) {
      for (const ax of spots) {
        if ((ax === 6 && ay === 6) || (ax === 6 && ay === size - 7) || (ax === size - 7 && ay === 6)) continue;
        for (let dy = -2; dy <= 2; dy++) {
          for (let dx = -2; dx <= 2; dx++) set(base, ax + dx, ay + dy, Math.max(Math.abs(dx), Math.abs(dy)) !== 1);
        }
      }
    }
    const format = (m, k) => {
      const data = k;  // level M's two bits are 00
      let rem = data;
      for (let i = 0; i < 10; i++) rem = (rem << 1) ^ ((rem >>> 9) * 0x537);
      const bits = ((data << 10) | rem) ^ 0x5412;
      const bit = (i) => ((bits >>> i) & 1) === 1;
      for (let i = 0; i <= 5; i++) set(m, 8, i, bit(i));
      set(m, 8, 7, bit(6));
      set(m, 8, 8, bit(7));
      set(m, 7, 8, bit(8));
      for (let i = 9; i < 15; i++) set(m, 14 - i, 8, bit(i));
      for (let i = 0; i < 8; i++) set(m, size - 1 - i, 8, bit(i));
      for (let i = 8; i < 15; i++) set(m, 8, size - 15 + i, bit(i));
      set(m, 8, size - 8, true);
    };
    format(base, 0);  // marks the format areas as fixed before the data goes in
    if (v >= 7) {
      let rem = v;
      for (let i = 0; i < 12; i++) rem = (rem << 1) ^ ((rem >>> 11) * 0x1f25);
      const bits = (v << 12) | rem;
      for (let i = 0; i < 18; i++) {
        const dark = ((bits >>> i) & 1) === 1, a = size - 11 + (i % 3), b = Math.floor(i / 3);
        set(base, a, b, dark);
        set(base, b, a, dark);
      }
    }
    let i = 0;
    for (let right = size - 1; right >= 1; right -= 2) {
      if (right === 6) right = 5;
      for (let step = 0; step < size; step++) {
        for (let j = 0; j < 2; j++) {
          const x = right - j, y = ((right + 1) & 2) === 0 ? size - 1 - step : step;
          if (!fixed[y][x] && i < stream.length * 8) {
            base[y][x] = ((stream[i >>> 3] >>> (7 - (i & 7))) & 1) === 1;
            i++;
          }
        }
      }
    }
    const masked = (k) => {
      const m = base.map((row, y) => row.map((dark, x) => (fixed[y][x] ? dark : dark !== MASKS[k](x, y))));
      format(m, k);
      return m;
    };
    let best = mask;
    if (best === undefined) {
      let low = Infinity;
      for (let k = 0; k < 8; k++) {
        const p = penalty(masked(k));
        if (p < low) [low, best] = [p, k];
      }
    }
    return { version: v, mask: best, modules: masked(best) };
  };

  // A PNG of the code: `scale` pixels a module, with the standard quiet zone of 4 modules.
  const png = (text, scale = 8, border = 4) => {
    const { modules } = matrix(text);
    const side = (modules.length + border * 2) * scale;
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = side;
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = "#fff";
    ctx.fillRect(0, 0, side, side);
    ctx.fillStyle = "#000";
    modules.forEach((row, y) => row.forEach((dark, x) => {
      if (dark) ctx.fillRect((x + border) * scale, (y + border) * scale, scale, scale);
    }));
    return new Promise((resolve, reject) => {
      canvas.toBlob((blob) => (blob ? resolve(blob) : reject(new Error("The QR code couldn't be drawn."))), "image/png");
    });
  };

  globalThis.OfferSealQR = { matrix, png };
})();
