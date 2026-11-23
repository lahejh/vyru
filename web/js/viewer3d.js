// A small 3D view for designs (no downloads): the parts drawn from their sizes and shapes, spun with the mouse,
// zoomed with the wheel; hovering a part shows its name and size, clicking picks it.
"use strict";

function viewer3d(canvas, design, opts = {}) {
  const gl = canvas.getContext("webgl", { antialias: true, preserveDrawingBuffer: true });
  if (!gl) { canvas.replaceWith(h("p", { class: "muted" }, "This browser can't show 3D here. The pictures below show the design.")); return null; }
  const VS = `attribute vec3 p; attribute vec3 n; uniform mat4 m; uniform mat4 v; varying vec3 vn; varying vec3 vp;
    void main(){ vn = n; vp = p; gl_Position = v * m * vec4(p, 1.0); }`;
  const FS = `precision mediump float; varying vec3 vn; varying vec3 vp; uniform vec3 c; uniform float hi; uniform float pick; uniform vec3 eye; uniform float metal;
    void main(){ if (pick > 0.5) { gl_FragColor = vec4(c, 1.0); return; }
      vec3 N = normalize(vn); vec3 L = normalize(vec3(0.4, -0.7, 0.8)); vec3 V = normalize(eye - vp);
      float d = max(dot(N, L), 0.0) * 0.75 + 0.3 + max(dot(N, normalize(vec3(-0.6, 0.3, 0.4))), 0.0) * 0.15;
      float s = pow(max(dot(reflect(-L, N), V), 0.0), metal > 0.5 ? 24.0 : 60.0) * (metal > 0.5 ? 0.7 : 0.18);
      vec3 col = c * d + s + hi * vec3(0.18, 0.14, 0.35); gl_FragColor = vec4(col, 1.0); }`;
  const sh = (type, src) => { const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s); return s; };
  const prog = gl.createProgram(); gl.attachShader(prog, sh(gl.VERTEX_SHADER, VS)); gl.attachShader(prog, sh(gl.FRAGMENT_SHADER, FS)); gl.linkProgram(prog);
  gl.useProgram(prog);
  const U = (k) => gl.getUniformLocation(prog, k), A = (k) => gl.getAttribLocation(prog, k);
  gl.enable(gl.DEPTH_TEST);

  // ---------------------------------------------------------------- meshes in mm, world coordinates (x right, y back, z up)
  function tri(out, a, b, c) { const u = sub(b, a), w = sub(c, a); const nrm = norm(cross(u, w)); for (const q of [a, b, c]) out.push(...q, ...nrm); }
  function triN(out, pts, ns) { for (let k = 0; k < 3; k++) out.push(...pts[k], ...ns[k]); }
  const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
  const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
  const norm = (a) => { const l = Math.hypot(...a) || 1; return [a[0] / l, a[1] / l, a[2] / l]; };
  function box(out, s) {
    const [w, d, hh] = s; const P = (x, y, z) => [x * w, y * d, z * hh];
    const quads = [[P(0,0,0),P(1,0,0),P(1,0,1),P(0,0,1)],[P(1,1,0),P(0,1,0),P(0,1,1),P(1,1,1)],[P(0,1,0),P(0,0,0),P(0,0,1),P(0,1,1)],
      [P(1,0,0),P(1,1,0),P(1,1,1),P(1,0,1)],[P(0,0,1),P(1,0,1),P(1,1,1),P(0,1,1)],[P(0,1,0),P(1,1,0),P(1,0,0),P(0,0,0)]];
    for (const q of quads) { tri(out, q[0], q[1], q[2]); tri(out, q[0], q[2], q[3]); }
  }
  function lathe(out, prof, cx, cy, sx = 1, sy = 1) {   // prof: [[r, z], ...] around a vertical axis at (cx, cy)
    const N = 40;
    for (let i = 0; i < prof.length - 1; i++) {
      const [r0, z0] = prof[i], [r1, z1] = prof[i + 1];
      const slope = [z1 - z0, r0 - r1];   // the outline's outward normal in (r, z)
      for (let k = 0; k < N; k++) {
        const a0 = (2 * Math.PI * k) / N, a1 = (2 * Math.PI * (k + 1)) / N;
        const p = (r, z, a) => [cx + r * Math.cos(a) * sx, cy + r * Math.sin(a) * sy, z];
        const nn = (a) => norm([slope[0] * Math.cos(a), slope[0] * Math.sin(a), slope[1]]);
        const q = [p(r0, z0, a0), p(r0, z0, a1), p(r1, z1, a1), p(r1, z1, a0)];
        if (r0 > 1e-6) triN(out, [q[0], q[2], q[1]], [nn(a0), nn(a1), nn(a1)]);
        if (r1 > 1e-6) triN(out, [q[0], q[3], q[2]], [nn(a0), nn(a0), nn(a1)]);
      }
    }
  }
  function tube(out, path, r, closed) {
    const N = 14, pts = closed ? [...path, path[0]] : path;
    for (let i = 0; i < pts.length - 1; i++) {
      const a = pts[i], b = pts[i + 1], t = norm(sub(b, a));
      let u = norm(cross(t, Math.abs(t[2]) < 0.9 ? [0, 0, 1] : [1, 0, 0])); const w = cross(t, u);
      const ring = (c) => Array.from({ length: N + 1 }, (_, k) => { const ang = (2 * Math.PI * k) / N; const nn = [u[0] * Math.cos(ang) + w[0] * Math.sin(ang), u[1] * Math.cos(ang) + w[1] * Math.sin(ang), u[2] * Math.cos(ang) + w[2] * Math.sin(ang)];
        return [[c[0] + nn[0] * r, c[1] + nn[1] * r, c[2] + nn[2] * r], nn]; });
      const ra = ring(a), rb = ring(b);
      for (let k = 0; k < N; k++) { triN(out, [ra[k][0], rb[k][0], rb[k + 1][0]], [ra[k][1], rb[k][1], rb[k + 1][1]]); triN(out, [ra[k][0], rb[k + 1][0], ra[k + 1][0]], [ra[k][1], rb[k + 1][1], ra[k + 1][1]]); }
    }
  }
  function partMesh(p) {
    const d = p.draw, [w, dd, hh] = d.size_mm, out = [];
    if (d.profile_local_mm) lathe(out, d.profile_local_mm, d.axis_mm[0], d.axis_mm[1], 1, 1);
    else if (d.path_local_mm) tube(out, d.path_local_mm, d.bar_r_mm, d.closed);
    else if (p.shape === "cylinder" || p.shape === "cone") {
      const top = p.shape === "cone" ? (d.top_mm || 0) / Math.max(w, 1e-6) : 1;
      lathe(out, [[0, 0], [0.5, 0], [0.5 * top, 1], [0, 1]].map(([r, z]) => [r * w, z * hh]), w / 2, dd / 2, 1, dd / Math.max(w, 1e-6));
    } else if (p.shape === "sphere") {
      const prof = Array.from({ length: 17 }, (_, k) => { const a = -Math.PI / 2 + (Math.PI * k) / 16; return [Math.cos(a) * w / 2, hh / 2 + Math.sin(a) * hh / 2]; });
      lathe(out, prof, w / 2, dd / 2, 1, dd / Math.max(w, 1e-6));
    } else box(out, d.size_mm);
    // turned a quarter about its centre (round parts lying down), then moved into place
    const rot = d.rotation_deg || [0, 0, 0], c = [w / 2, dd / 2, hh / 2], pos = d.position_mm;
    const R = rotMat(rot);
    for (let i = 0; i < out.length; i += 6) {
      const v = apply(R, sub(out.slice(i, i + 3), c)), nn = apply(R, out.slice(i + 3, i + 6));
      out[i] = v[0] + c[0] + pos[0]; out[i + 1] = v[1] + c[1] + pos[1]; out[i + 2] = v[2] + c[2] + pos[2];
      out[i + 3] = nn[0]; out[i + 4] = nn[1]; out[i + 5] = nn[2];
    }
    return new Float32Array(out);
  }
  function rotMat([ax, ay, az]) {
    const [x, y, z] = [ax, ay, az].map((v) => (v * Math.PI) / 180);
    const X = [[1,0,0],[0,Math.cos(x),-Math.sin(x)],[0,Math.sin(x),Math.cos(x)]], Y = [[Math.cos(y),0,Math.sin(y)],[0,1,0],[-Math.sin(y),0,Math.cos(y)]], Z = [[Math.cos(z),-Math.sin(z),0],[Math.sin(z),Math.cos(z),0],[0,0,1]];
    const mul = (a, b) => a.map((r) => [0, 1, 2].map((j) => r[0] * b[0][j] + r[1] * b[1][j] + r[2] * b[2][j]));
    return mul(Z, mul(Y, X));
  }
  const apply = (M, v) => M.map((r) => r[0] * v[0] + r[1] * v[1] + r[2] * v[2]);

  let parts = [];
  function load(d) {
    parts.forEach((p) => gl.deleteBuffer(p.buf));
    parts = d.parts.map((p, k) => { const data = partMesh(p); const buf = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, buf); gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
      return { ...p, buf, count: data.length / 6, id: [((k + 1) & 255) / 255, (((k + 1) >> 8) & 255) / 255, 0] }; });
    const o = d.overall_mm; center = [o[0] / 2, o[1] / 2, o[2] / 2]; radius = Math.max(...o, 1);
    draw();
  }
  // ---------------------------------------------------------------- camera: drag to spin, wheel to zoom
  let yaw = -35, pitch = 22, dist = 2.4, center = [0, 0, 0], radius = 1, hover = -1, picked = -1;
  function mats() {
    const aspect = canvas.width / canvas.height, f = 1 / Math.tan((35 * Math.PI) / 360), near = radius * 0.05, far = radius * 20;
    const ya = (yaw * Math.PI) / 180, pa = (pitch * Math.PI) / 180, r = radius * dist;
    const eye = [center[0] + r * Math.cos(pa) * Math.sin(ya), center[1] - r * Math.cos(pa) * Math.cos(ya), center[2] + r * Math.sin(pa)];
    const zA = norm(sub(eye, center)), xA = norm(cross([0, 0, 1], zA)), yA = cross(zA, xA);
    const view = [xA[0], yA[0], zA[0], 0, xA[1], yA[1], zA[1], 0, xA[2], yA[2], zA[2], 0,
      -(xA[0] * eye[0] + xA[1] * eye[1] + xA[2] * eye[2]), -(yA[0] * eye[0] + yA[1] * eye[1] + yA[2] * eye[2]), -(zA[0] * eye[0] + zA[1] * eye[1] + zA[2] * eye[2]), 1];
    const proj = [f / aspect, 0, 0, 0, 0, f, 0, 0, 0, 0, (far + near) / (near - far), -1, 0, 0, (2 * far * near) / (near - far), 0];
    const pv = new Float32Array(16);
    for (let i = 0; i < 4; i++) for (let j = 0; j < 4; j++) { let s = 0; for (let k = 0; k < 4; k++) s += proj[k * 4 + j] * view[i * 4 + k]; pv[i * 4 + j] = s; }
    return { pv, eye };
  }
  function render(pick) {
    const { pv, eye } = mats();
    gl.viewport(0, 0, canvas.width, canvas.height);
    const bg = pick ? [0, 0, 0] : getComputedStyle(canvas).getPropertyValue("--v3d-bg").trim() === "light" ? [0.95, 0.95, 0.96] : [0.11, 0.11, 0.13];
    gl.clearColor(bg[0], bg[1], bg[2], 1); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    gl.uniformMatrix4fv(U("v"), false, pv); gl.uniformMatrix4fv(U("m"), false, new Float32Array([1,0,0,0, 0,1,0,0, 0,0,1,0, 0,0,0,1]));
    gl.uniform3fv(U("eye"), eye); gl.uniform1f(U("pick"), pick ? 1 : 0);
    parts.forEach((p, k) => {
      gl.bindBuffer(gl.ARRAY_BUFFER, p.buf);
      gl.enableVertexAttribArray(A("p")); gl.vertexAttribPointer(A("p"), 3, gl.FLOAT, false, 24, 0);
      gl.enableVertexAttribArray(A("n")); gl.vertexAttribPointer(A("n"), 3, gl.FLOAT, false, 24, 12);
      gl.uniform3fv(U("c"), pick ? p.id : p.colour); gl.uniform1f(U("metal"), p.metal ? 1 : 0);
      gl.uniform1f(U("hi"), !pick && (k === hover || k === picked) ? 1 : 0);
      gl.drawArrays(gl.TRIANGLES, 0, p.count);
    });
  }
  function draw() { size(); render(false); }
  function size() { const r = canvas.getBoundingClientRect(), dpr = window.devicePixelRatio || 1; const w = Math.max(10, Math.round(r.width * dpr)), hh = Math.max(10, Math.round(r.height * dpr));
    if (canvas.width !== w || canvas.height !== hh) { canvas.width = w; canvas.height = hh; } }
  function partAt(e) {
    const r = canvas.getBoundingClientRect(), dpr = window.devicePixelRatio || 1;
    render(true);
    const px = new Uint8Array(4); gl.readPixels(Math.round((e.clientX - r.left) * dpr), Math.round(canvas.height - (e.clientY - r.top) * dpr), 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, px);
    render(false);
    const id = px[0] + (px[1] << 8) - 1;
    return id >= 0 && id < parts.length ? id : -1;
  }
  let drag = null;
  canvas.addEventListener("pointerdown", (e) => { drag = { x: e.clientX, y: e.clientY, moved: false }; canvas.setPointerCapture(e.pointerId); });
  canvas.addEventListener("pointermove", (e) => {
    if (drag) { const dx = e.clientX - drag.x, dy = e.clientY - drag.y; if (Math.abs(dx) + Math.abs(dy) > 2) drag.moved = true;
      yaw += dx * 0.4; pitch = Math.max(-80, Math.min(85, pitch + dy * 0.4)); drag.x = e.clientX; drag.y = e.clientY; render(false); return; }
    const k = partAt(e); if (k !== hover) { hover = k; render(false); }
    if (opts.onHover) opts.onHover(k >= 0 ? parts[k] : null, e);
  });
  canvas.addEventListener("pointerup", (e) => { const was = drag; drag = null; if (was && !was.moved) { picked = partAt(e); render(false); if (opts.onPick) opts.onPick(picked >= 0 ? parts[picked] : null); } });
  canvas.addEventListener("pointerleave", () => { hover = -1; render(false); if (opts.onHover) opts.onHover(null); });
  canvas.addEventListener("wheel", (e) => { e.preventDefault(); dist = Math.max(0.8, Math.min(8, dist * (e.deltaY > 0 ? 1.1 : 0.9))); render(false); }, { passive: false });
  canvas.addEventListener("keydown", (e) => { const k = { ArrowLeft: [-10, 0], ArrowRight: [10, 0], ArrowUp: [0, 8], ArrowDown: [0, -8] }[e.key];
    if (k) { e.preventDefault(); yaw += k[0]; pitch = Math.max(-80, Math.min(85, pitch + k[1])); render(false); } });
  new ResizeObserver(() => draw()).observe(canvas);
  load(design);
  return { load, pick: (name) => { picked = parts.findIndex((p) => p.name === name); render(false); }, draw };
}
