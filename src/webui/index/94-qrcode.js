  // Minimal ISO/IEC 18004 QR Code encoder (Byte mode, ECC Level L, versions 1-16, up to 586 UTF-8 bytes)
  // used to render a scannable SVG QR code for WireGuard phone configs without external libraries.
  var tc100QrMatrix = (function () {
    // [totalDataCodewords, ecPerBlock, numBlocks] for ECC Level L, versions 1..16
    var SPEC = [
      null,
      [19, 7, 1], [34, 10, 1], [55, 15, 1], [80, 20, 1],
      [108, 26, 1], [136, 18, 2], [156, 20, 2], [194, 24, 2],
      [232, 30, 2], [274, 18, 4], [324, 20, 4], [370, 24, 4],
      [428, 26, 4], [461, 30, 4], [523, 22, 6], [589, 24, 6]
    ];
    var ALIGN = [
      null, [], [6, 18], [6, 22], [6, 26], [6, 30], [6, 34],
      [6, 22, 38], [6, 24, 42], [6, 26, 46], [6, 28, 50],
      [6, 30, 54], [6, 32, 58], [6, 34, 62], [6, 26, 46, 66],
      [6, 26, 48, 70], [6, 26, 50, 74]
    ];

    function utf8Bytes(str) {
      var out = [];
      for (var i = 0; i < str.length; i++) {
        var c = str.charCodeAt(i);
        if (c < 0x80) {
          out.push(c);
        } else if (c < 0x800) {
          out.push(0xc0 | (c >> 6), 0x80 | (c & 0x3f));
        } else if (c >= 0xd800 && c <= 0xdbff && i + 1 < str.length) {
          var c2 = str.charCodeAt(++i);
          var cp = 0x10000 + (((c - 0xd800) << 10) | (c2 - 0xdc00));
          out.push(0xf0 | (cp >> 18), 0x80 | ((cp >> 12) & 0x3f), 0x80 | ((cp >> 6) & 0x3f), 0x80 | (cp & 0x3f));
        } else {
          out.push(0xe0 | (c >> 12), 0x80 | ((c >> 6) & 0x3f), 0x80 | (c & 0x3f));
        }
      }
      return out;
    }

    function gfMul(x, y) {
      var z = 0;
      for (var i = 7; i >= 0; i--) {
        z = (z << 1) ^ ((z >> 7) * 0x11d);
        z ^= ((y >> i) & 1) * x;
      }
      return z;
    }

    function rsDivisor(deg) {
      var res = new Array(deg);
      for (var i = 0; i < deg; i++) res[i] = 0;
      res[deg - 1] = 1;
      var root = 1;
      for (var j = 0; j < deg; j++) {
        for (var k = 0; k < deg; k++) {
          res[k] = gfMul(res[k], root);
          if (k + 1 < deg) res[k] ^= res[k + 1];
        }
        root = gfMul(root, 0x02);
      }
      return res;
    }

    function rsRemainder(data, div) {
      var res = new Array(div.length);
      for (var i = 0; i < div.length; i++) res[i] = 0;
      for (var j = 0; j < data.length; j++) {
        var factor = data[j] ^ res.shift();
        res.push(0);
        for (var k = 0; k < div.length; k++) res[k] ^= gfMul(div[k], factor);
      }
      return res;
    }

    function bchFormat(mask) {
      // ECC Level L = 01
      var data = (1 << 3) | mask;
      var rem = data;
      for (var i = 0; i < 10; i++) rem = (rem << 1) ^ ((rem >> 9) * 0x537);
      return ((data << 10) | rem) ^ 0x5412;
    }

    function bchVersion(ver) {
      var rem = ver;
      for (var i = 0; i < 12; i++) rem = (rem << 1) ^ ((rem >> 11) * 0x1f25);
      return (ver << 12) | rem;
    }

    function maskBit(m, r, c) {
      switch (m) {
        case 0: return ((r + c) % 2) === 0;
        case 1: return (r % 2) === 0;
        case 2: return (c % 3) === 0;
        case 3: return ((r + c) % 3) === 0;
        case 4: return (((r >> 1) + Math.floor(c / 3)) % 2) === 0;
        case 5: return (((r * c) % 2) + ((r * c) % 3)) === 0;
        case 6: return ((((r * c) % 2) + ((r * c) % 3)) % 2) === 0;
        default: return ((((r + c) % 2) + ((r * c) % 3)) % 2) === 0;
      }
    }

    function penalty(grid, n) {
      var score = 0, r, c, run, dark = 0;
      for (r = 0; r < n; r++) {
        run = 1;
        for (c = 0; c < n; c++) {
          if (grid[r][c]) dark++;
          if (c > 0) {
            if (grid[r][c] === grid[r][c - 1]) {
              run++;
              if (run === 5) score += 3;
              else if (run > 5) score += 1;
            } else run = 1;
          }
          if (r > 0 && c > 0 && grid[r][c] === grid[r - 1][c] && grid[r][c] === grid[r][c - 1] && grid[r][c] === grid[r - 1][c - 1]) {
            score += 3;
          }
        }
      }
      for (c = 0; c < n; c++) {
        run = 1;
        for (r = 1; r < n; r++) {
          if (grid[r][c] === grid[r - 1][c]) {
            run++;
            if (run === 5) score += 3;
            else if (run > 5) score += 1;
          } else run = 1;
        }
      }
      var k = Math.floor(Math.abs(dark * 20 - n * n * 10) / (n * n));
      return score + k * 10;
    }

    return function encode(text) {
      var bytes = utf8Bytes(String(text || ""));
      var ver = 0;
      for (var v = 1; v < SPEC.length; v++) {
        var ccBits = v <= 9 ? 8 : 16;
        if (4 + ccBits + bytes.length * 8 <= SPEC[v][0] * 8) { ver = v; break; }
      }
      if (!ver) return null;

      var spec = SPEC[ver], dataCap = spec[0], ecLen = spec[1], numBlocks = spec[2];
      var bits = [];
      function pushBits(val, len) {
        for (var i = len - 1; i >= 0; i--) bits.push((val >> i) & 1);
      }
      pushBits(4, 4); // Byte mode
      pushBits(bytes.length, ver <= 9 ? 8 : 16);
      for (var i = 0; i < bytes.length; i++) pushBits(bytes[i], 8);
      var capBits = dataCap * 8;
      for (var t = 0; t < 4 && bits.length < capBits; t++) bits.push(0);
      while (bits.length % 8 !== 0) bits.push(0);
      var pad = [0xec, 0x11], pi = 0;
      while (bits.length < capBits) pushBits(pad[(pi++) & 1], 8);

      var data = [];
      for (var b = 0; b < dataCap; b++) {
        var byteVal = 0;
        for (var bit = 0; bit < 8; bit++) byteVal = (byteVal << 1) | bits[b * 8 + bit];
        data.push(byteVal);
      }

      var shortLen = Math.floor(dataCap / numBlocks);
      var longCount = dataCap % numBlocks;
      var shortCount = numBlocks - longCount;
      var div = rsDivisor(ecLen);
      var dBlocks = [], eBlocks = [], pos = 0;
      for (var bl = 0; bl < numBlocks; bl++) {
        var len = shortLen + (bl >= shortCount ? 1 : 0);
        var blk = data.slice(pos, pos + len);
        pos += len;
        dBlocks.push(blk);
        eBlocks.push(rsRemainder(blk, div));
      }

      var codewords = [];
      for (var ci = 0; ci < shortLen + (longCount ? 1 : 0); ci++) {
        for (var bj = 0; bj < numBlocks; bj++) {
          if (ci < dBlocks[bj].length) codewords.push(dBlocks[bj][ci]);
        }
      }
      for (var ei = 0; ei < ecLen; ei++) {
        for (var ek = 0; ek < numBlocks; ek++) codewords.push(eBlocks[ek][ei]);
      }

      var n = ver * 4 + 17;
      var func = [], base = [];
      for (var r = 0; r < n; r++) {
        func.push(new Array(n));
        base.push(new Array(n));
        for (var c = 0; c < n; c++) { func[r][c] = false; base[r][c] = false; }
      }
      function setFunc(rr, cc, val) {
        if (rr >= 0 && rr < n && cc >= 0 && cc < n) { func[rr][cc] = true; base[rr][cc] = !!val; }
      }
      function finder(tr, tc) {
        for (var dr = -1; dr <= 7; dr++) {
          for (var dc = -1; dc <= 7; dc++) {
            var d = Math.max(Math.abs(dr - 3), Math.abs(dc - 3));
            setFunc(tr + dr, tc + dc, d !== 2 && d !== 4);
          }
        }
      }
      finder(0, 0);
      finder(0, n - 7);
      finder(n - 7, 0);

      for (var k = 0; k < n; k++) {
        if (!func[6][k]) setFunc(6, k, (k & 1) === 0);
        if (!func[k][6]) setFunc(k, 6, (k & 1) === 0);
      }

      var al = ALIGN[ver];
      for (var ai = 0; ai < al.length; ai++) {
        for (var aj = 0; aj < al.length; aj++) {
          if ((ai === 0 && aj === 0) || (ai === 0 && aj === al.length - 1) || (ai === al.length - 1 && aj === 0)) continue;
          for (var dr = -2; dr <= 2; dr++) {
            for (var dc = -2; dc <= 2; dc++) {
              setFunc(al[ai] + dr, al[aj] + dc, Math.max(Math.abs(dr), Math.abs(dc)) !== 1);
            }
          }
        }
      }

      // Reserve format info + dark module
      for (var fi = 0; fi <= 8; fi++) {
        if (fi !== 6) { setFunc(8, fi, false); setFunc(fi, 8, false); }
      }
      for (var fj = 0; fj < 8; fj++) setFunc(8, n - 1 - fj, false);
      for (var fk = 0; fk < 7; fk++) setFunc(n - 1 - fk, 8, false);
      setFunc(n - 8, 8, true);

      if (ver >= 7) {
        var vb = bchVersion(ver);
        for (var vi = 0; vi < 18; vi++) {
          var vbit = ((vb >> vi) & 1) !== 0;
          var vr = Math.floor(vi / 3), vc = n - 11 + (vi % 3);
          setFunc(vr, vc, vbit);
          setFunc(vc, vr, vbit);
        }
      }

      // Place data bits in upward/downward zigzag
      var bitIdx = 0, totalBits = codewords.length * 8;
      for (var right = n - 1; right >= 1; right -= 2) {
        if (right === 6) right = 5;
        for (var vert = 0; vert < n; vert++) {
          for (var dx = 0; dx < 2; dx++) {
            var col = right - dx;
            var upward = (((right + 1) & 2) === 0);
            var row = upward ? (n - 1 - vert) : vert;
            if (!func[row][col]) {
              var bitVal = false;
              if (bitIdx < totalBits) {
                bitVal = ((codewords[bitIdx >> 3] >> (7 - (bitIdx & 7))) & 1) !== 0;
                bitIdx++;
              }
              base[row][col] = bitVal;
            }
          }
        }
      }

      function applyFormat(grid, m) {
        var fb = bchFormat(m);
        for (var i = 0; i <= 5; i++) grid[8][i] = ((fb >> (14 - i)) & 1) !== 0;
        grid[8][7] = ((fb >> 8) & 1) !== 0;
        grid[8][8] = ((fb >> 7) & 1) !== 0;
        grid[7][8] = ((fb >> 6) & 1) !== 0;
        for (var j = 0; j <= 5; j++) grid[j][8] = ((fb >> j) & 1) !== 0;
        for (var k = 0; k < 7; k++) grid[n - 1 - k][8] = ((fb >> (14 - k)) & 1) !== 0;
        for (var l = 0; l < 8; l++) grid[8][n - 1 - l] = ((fb >> l) & 1) !== 0;
        grid[n - 8][8] = true;
      }

      var bestGrid = null, bestScore = 1e9;
      for (var m = 0; m < 8; m++) {
        var g = [];
        for (var mr = 0; mr < n; mr++) {
          var grow = new Array(n);
          for (var mc = 0; mc < n; mc++) {
            grow[mc] = func[mr][mc] ? base[mr][mc] : (base[mr][mc] !== maskBit(m, mr, mc));
          }
          g.push(grow);
        }
        applyFormat(g, m);
        var sc = penalty(g, n);
        if (sc < bestScore) { bestScore = sc; bestGrid = g; }
      }
      return bestGrid;
    };
  })();

  function tc100QrSvgElement(text, sizePx) {
    var m = tc100QrMatrix(text);
    if (!m) return null;
    var n = m.length, q = 4, total = n + q * 2;
    var parts = [];
    for (var r = 0; r < n; r++) {
      for (var c = 0; c < n; c++) {
        if (m[r][c]) parts.push("M" + (c + q) + "," + (r + q) + "h1v1h-1z");
      }
    }
    var ns = "http://www.w3.org/2000/svg";
    var svg = document.createElementNS(ns, "svg");
    svg.setAttribute("viewBox", "0 0 " + total + " " + total);
    svg.setAttribute("width", String(sizePx || 220));
    svg.setAttribute("height", String(sizePx || 220));
    svg.setAttribute("role", "img");
    svg.setAttribute("aria-label", "WireGuard QR code");
    svg.style.display = "block";
    svg.style.background = "#fff";
    svg.style.borderRadius = "4px";
    var bg = document.createElementNS(ns, "rect");
    bg.setAttribute("width", String(total));
    bg.setAttribute("height", String(total));
    bg.setAttribute("fill", "#fff");
    var path = document.createElementNS(ns, "path");
    path.setAttribute("d", parts.join(""));
    path.setAttribute("fill", "#000");
    svg.appendChild(bg);
    svg.appendChild(path);
    return svg;
  }
