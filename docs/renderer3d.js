"use strict";

/**
 * 軽量 3D ソフトウェアレンダリングエンジン (Canvas 2D)
 * python/game.py の Renderer3D をそのまま移植
 */
(function (global) {
  const TAU = Math.PI * 2;

  function vSub(a, b) {
    return [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
  }

  function vAdd(a, b) {
    return [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
  }

  function vCross(a, b) {
    return [
      a[1] * b[2] - a[2] * b[1],
      a[2] * b[0] - a[0] * b[2],
      a[0] * b[1] - a[1] * b[0],
    ];
  }

  function vDot(a, b) {
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  }

  function vNorm(a) {
    const len = Math.hypot(a[0], a[1], a[2]);
    if (len < 1e-8) return [0, 1, 0];
    return [a[0] / len, a[1] / len, a[2] / len];
  }

  function shadeColor(base, intensity) {
    const k = Math.max(0.22, Math.min(1.25, intensity));
    return [
      Math.max(0, Math.min(255, Math.floor(base[0] * k))),
      Math.max(0, Math.min(255, Math.floor(base[1] * k))),
      Math.max(0, Math.min(255, Math.floor(base[2] * k))),
    ];
  }

  function rgbStr(col, alpha = 1) {
    if (alpha >= 0.999) {
      return `rgb(${col[0]},${col[1]},${col[2]})`;
    }
    return `rgba(${col[0]},${col[1]},${col[2]},${alpha})`;
  }

  function rotatePoint(p, rx = 0, ry = 0, rz = 0) {
    let x = p[0];
    let y = p[1];
    let z = p[2];
    if (rz) {
      const cz = Math.cos(rz);
      const sz = Math.sin(rz);
      const nx = x * cz - y * sz;
      const ny = x * sz + y * cz;
      x = nx;
      y = ny;
    }
    if (rx) {
      const cx = Math.cos(rx);
      const sx = Math.sin(rx);
      const ny = y * cx - z * sx;
      const nz = y * sx + z * cx;
      y = ny;
      z = nz;
    }
    if (ry) {
      const cy = Math.cos(ry);
      const sy = Math.sin(ry);
      const nx = x * cy + z * sy;
      const nz = -x * sy + z * cy;
      x = nx;
      z = nz;
    }
    return [x, y, z];
  }

  class Renderer3D {
    constructor(width, height, fovDeg = 44.0) {
      this.width = width;
      this.height = height;
      this.cx = width * 0.5;
      this.cy = height * 0.4;
      this.focal = (height * 0.5) / Math.tan(((fovDeg * 0.5) * Math.PI) / 180);
      this.lightDir = vNorm([0.42, 0.84, 0.48]);

      this.camPos = [0, 5.4, 11.8];
      this.camRight = [1, 0, 0];
      this.camUp = [0, 1, 0];
      this.camFwd = [0, 0, -1];
      this._drawItems = [];
    }

    setViewportCenter(cx, cy) {
      this.cx = cx;
      this.cy = cy;
    }

    setCamera(pos, target) {
      this.camPos = pos;
      const fwd = vNorm(vSub(target, pos));
      const worldUp = [0, 1, 0];
      const right = vNorm(vCross(fwd, worldUp));
      const up = vCross(right, fwd);
      this.camFwd = fwd;
      this.camRight = right;
      this.camUp = up;
    }

    beginFrame() {
      this._drawItems.length = 0;
    }

    project(p) {
      const rel = vSub(p, this.camPos);
      const vx = vDot(rel, this.camRight);
      const vy = vDot(rel, this.camUp);
      const vz = vDot(rel, this.camFwd);
      if (vz <= 0.35) return null;
      const invZ = this.focal / vz;
      return [this.cx + vx * invZ, this.cy - vy * invZ, vz];
    }

    addFace(verts, color, outline = null, cullBackface = true, unlit = false, zBias = 0) {
      if (verts.length < 3) return;
      const e1 = vSub(verts[1], verts[0]);
      const e2 = vSub(verts[2], verts[0]);
      const normal = vNorm(vCross(e1, e2));

      if (cullBackface) {
        const toCam = vSub(this.camPos, verts[0]);
        if (vDot(normal, toCam) <= 0) return;
      }

      const projPts = [];
      let zSum = 0;
      for (let i = 0; i < verts.length; i++) {
        const pr = this.project(verts[i]);
        if (!pr) return;
        projPts.push([pr[0], pr[1]]);
        zSum += pr[2];
      }

      const avgZ = zSum / verts.length + zBias;
      let litCol = color;
      if (!unlit) {
        const ndotl = Math.max(0, vDot(normal, this.lightDir));
        litCol = shadeColor(color, 0.44 + 0.68 * ndotl);
      }

      this._drawItems.push({ z: avgZ, kind: "poly", pts: projPts, col: litCol, outline });
    }

    addLine(p1, p2, color, width = 2, zBias = -0.05) {
      const pr1 = this.project(p1);
      const pr2 = this.project(p2);
      if (!pr1 || !pr2) return;
      const avgZ = (pr1[2] + pr2[2]) * 0.5 + zBias;
      this._drawItems.push({
        z: avgZ,
        kind: "line",
        p1: [pr1[0], pr1[1]],
        p2: [pr2[0], pr2[1]],
        col: color,
        width,
      });
    }

    addSphereDot(center, radius3d, color, zBias = -0.02) {
      const pr = this.project(center);
      if (!pr) return;
      const rPx = Math.max(1.5, (radius3d * this.focal) / pr[2]);
      this._drawItems.push({
        z: pr[2] + zBias,
        kind: "circle",
        x: pr[0],
        y: pr[1],
        r: rPx,
        col: color,
      });
    }

    addBox(center, size, color, rot = [0, 0, 0], outline = null, zBias = 0) {
      const hx = size[0] * 0.5;
      const hy = size[1] * 0.5;
      const hz = size[2] * 0.5;
      const local = [
        [-hx, -hy, -hz], [hx, -hy, -hz], [hx, hy, -hz], [-hx, hy, -hz],
        [-hx, -hy, hz], [hx, -hy, hz], [hx, hy, hz], [-hx, hy, hz],
      ];
      const [rx, ry, rz] = rot;
      const world = local.map((v) => vAdd(rotatePoint(v, rx, ry, rz), center));
      const faces = [
        [world[4], world[5], world[6], world[7]], // Front (+Z)
        [world[1], world[0], world[3], world[2]], // Back (-Z)
        [world[0], world[4], world[7], world[3]], // Left (-X)
        [world[5], world[1], world[2], world[6]], // Right (+X)
        [world[7], world[6], world[2], world[3]], // Top (+Y)
        [world[0], world[1], world[5], world[4]], // Bottom (-Y)
      ];
      for (const f of faces) {
        this.addFace(f, color, outline, true, false, zBias);
      }
    }

    addCylinder(
      center,
      radiusTop,
      radiusBot,
      height,
      segments,
      color,
      rot = [0, 0, 0],
      topColor = null,
      outline = null,
      zBias = 0
    ) {
      const hy = height * 0.5;
      const [rx, ry, rz] = rot;
      const topRing = [];
      const botRing = [];
      for (let i = 0; i < segments; i++) {
        const ang = (TAU * i) / segments;
        const ca = Math.cos(ang);
        const sa = Math.sin(ang);
        topRing.push(vAdd(rotatePoint([ca * radiusTop, hy, sa * radiusTop], rx, ry, rz), center));
        botRing.push(vAdd(rotatePoint([ca * radiusBot, -hy, sa * radiusBot], rx, ry, rz), center));
      }

      for (let i = 0; i < segments; i++) {
        const nxt = (i + 1) % segments;
        this.addFace(
          [botRing[nxt], botRing[i], topRing[i], topRing[nxt]],
          color,
          outline,
          true,
          false,
          zBias
        );
      }
      this.addFace([...topRing].reverse(), topColor || color, outline, true, false, zBias);
      this.addFace(botRing, color, outline, true, false, zBias);
    }

    addRing3D(center, radius, color, segments = 24, width = 3, zBias = -0.08) {
      const pts = [];
      for (let i = 0; i < segments; i++) {
        const ang = (TAU * i) / segments;
        pts.push([center[0] + Math.cos(ang) * radius, center[1], center[2] + Math.sin(ang) * radius]);
      }
      for (let i = 0; i < segments; i++) {
        this.addLine(pts[i], pts[(i + 1) % segments], color, width, zBias);
      }
    }

    flush(ctx) {
      this._drawItems.sort((a, b) => b.z - a.z);
      ctx.lineJoin = "round";
      ctx.lineCap = "round";
      for (let i = 0; i < this._drawItems.length; i++) {
        const item = this._drawItems[i];
        if (item.kind === "poly") {
          const pts = item.pts;
          ctx.beginPath();
          ctx.moveTo(pts[0][0], pts[0][1]);
          for (let j = 1; j < pts.length; j++) {
            ctx.lineTo(pts[j][0], pts[j][1]);
          }
          ctx.closePath();
          ctx.fillStyle = rgbStr(item.col);
          ctx.fill();
          if (item.outline) {
            ctx.strokeStyle = rgbStr(item.outline);
            ctx.lineWidth = 1;
            ctx.stroke();
          }
        } else if (item.kind === "line") {
          ctx.beginPath();
          ctx.moveTo(item.p1[0], item.p1[1]);
          ctx.lineTo(item.p2[0], item.p2[1]);
          ctx.strokeStyle = rgbStr(item.col);
          ctx.lineWidth = item.width;
          ctx.stroke();
        } else if (item.kind === "circle") {
          ctx.beginPath();
          ctx.arc(item.x, item.y, item.r, 0, TAU);
          ctx.fillStyle = rgbStr(item.col);
          ctx.fill();
        }
      }
    }
  }

  global.Renderer3D = Renderer3D;
  global.rgbStr = rgbStr;
})(window);
