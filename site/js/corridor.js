/* Tripwire corridor: a small hand-rolled WebGL scene. No libraries, no CDN.
   Renders a perspective corridor with a tripwire ribbon that reacts to
   real fault timings. Degrades to a static fallback if WebGL is
   unavailable or prefers-reduced-motion is set. */
(function () {
  "use strict";

  var mat4 = {
    create: function () { return new Float32Array(16); },
    identity: function (out) {
      out.set([1,0,0,0, 0,1,0,0, 0,0,1,0, 0,0,0,1]);
      return out;
    },
    multiply: function (out, a, b) {
      var a00=a[0],a01=a[1],a02=a[2],a03=a[3],
          a10=a[4],a11=a[5],a12=a[6],a13=a[7],
          a20=a[8],a21=a[9],a22=a[10],a23=a[11],
          a30=a[12],a31=a[13],a32=a[14],a33=a[15];
      for (var i = 0; i < 4; i++) {
        var b0=b[i*4],b1=b[i*4+1],b2=b[i*4+2],b3=b[i*4+3];
        out[i*4]   = a00*b0 + a10*b1 + a20*b2 + a30*b3;
        out[i*4+1] = a01*b0 + a11*b1 + a21*b2 + a31*b3;
        out[i*4+2] = a02*b0 + a12*b1 + a22*b2 + a32*b3;
        out[i*4+3] = a03*b0 + a13*b1 + a23*b2 + a33*b3;
      }
      return out;
    },
    perspective: function (out, fovy, aspect, near, far) {
      var f = 1.0 / Math.tan(fovy / 2);
      out.set([
        f/aspect,0,0,0,
        0,f,0,0,
        0,0,(far+near)/(near-far),-1,
        0,0,(2*far*near)/(near-far),0
      ]);
      return out;
    },
    lookAt: function (out, eye, center, up) {
      var z0=eye[0]-center[0], z1=eye[1]-center[1], z2=eye[2]-center[2];
      var len = Math.hypot(z0,z1,z2) || 1; z0/=len; z1/=len; z2/=len;
      var x0=up[1]*z2-up[2]*z1, x1=up[2]*z0-up[0]*z2, x2=up[0]*z1-up[1]*z0;
      len = Math.hypot(x0,x1,x2) || 1; x0/=len; x1/=len; x2/=len;
      var y0=z1*x2-z2*x1, y1=z2*x0-z0*x2, y2=z0*x1-z1*x0;
      out.set([
        x0,y0,z0,0,
        x1,y1,z1,0,
        x2,y2,z2,0,
        -(x0*eye[0]+x1*eye[1]+x2*eye[2]),
        -(y0*eye[0]+y1*eye[1]+y2*eye[2]),
        -(z0*eye[0]+z1*eye[1]+z2*eye[2]),
        1
      ]);
      return out;
    }
  };

  function compileShader(gl, type, src) {
    var sh = gl.createShader(type);
    gl.shaderSource(sh, src);
    gl.compileShader(sh);
    if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) {
      var log = gl.getShaderInfoLog(sh);
      gl.deleteShader(sh);
      throw new Error("shader compile failed: " + log);
    }
    return sh;
  }
  function makeProgram(gl, vsSrc, fsSrc) {
    var vs = compileShader(gl, gl.VERTEX_SHADER, vsSrc);
    var fs = compileShader(gl, gl.FRAGMENT_SHADER, fsSrc);
    var prog = gl.createProgram();
    gl.attachShader(prog, vs);
    gl.attachShader(prog, fs);
    gl.linkProgram(prog);
    if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) {
      var log = gl.getProgramInfoLog(prog);
      throw new Error("program link failed: " + log);
    }
    return prog;
  }

  // ---- shaders ----
  var SURFACE_VS =
    "attribute vec3 aPosition;\n" +
    "uniform mat4 uProj, uView;\n" +
    "varying vec3 vWorldPos;\n" +
    "void main() {\n" +
    "  vWorldPos = aPosition;\n" +
    "  gl_Position = uProj * uView * vec4(aPosition, 1.0);\n" +
    "}\n";

  var SURFACE_FS =
    "precision mediump float;\n" +
    "varying vec3 vWorldPos;\n" +
    "uniform vec3 uColor;\n" +
    "uniform vec3 uLightPos;\n" +
    "uniform float uTime;\n" +
    "float hash(vec2 p) { return fract(sin(dot(p, vec2(41.3, 289.1))) * 43758.5453); }\n" +
    "void main() {\n" +
    "  float d = distance(vWorldPos, uLightPos);\n" +
    "  float lit = clamp(1.4 - d * 0.045, 0.08, 1.0);\n" +
    "  float grain = (hash(vWorldPos.xz * 3.1 + floor(uTime * 6.0)) - 0.5) * 0.045;\n" +
    "  float fogZ = clamp(1.0 - (vWorldPos.z - uLightPos.z + 8.0) / 70.0, 0.0, 1.0);\n" +
    "  vec3 col = uColor * lit * (0.85 + fogZ * 0.3) + grain;\n" +
    "  gl_FragColor = vec4(col, 1.0);\n" +
    "}\n";

  var RIBBON_VS =
    "attribute vec3 aPosition;\n" +
    "attribute float aIntensity;\n" +
    "uniform mat4 uProj, uView;\n" +
    "varying float vIntensity;\n" +
    "void main() {\n" +
    "  vIntensity = aIntensity;\n" +
    "  gl_Position = uProj * uView * vec4(aPosition, 1.0);\n" +
    "}\n";

  var RIBBON_FS =
    "precision mediump float;\n" +
    "varying float vIntensity;\n" +
    "void main() {\n" +
    "  vec3 calm = vec3(0.31, 0.84, 0.55);\n" +
    "  vec3 bad = vec3(1.0, 0.38, 0.38);\n" +
    "  float t = clamp(vIntensity, 0.0, 1.0);\n" +
    "  vec3 col = mix(calm, bad, t);\n" +
    "  float flash = clamp(vIntensity - 1.0, 0.0, 1.0);\n" +
    "  col += vec3(flash);\n" +
    "  gl_FragColor = vec4(col, 1.0);\n" +
    "}\n";

  var GLOW_VS =
    "attribute vec2 aQuad;\n" +
    "uniform vec3 uCenter;\n" +
    "uniform vec3 uCamRight, uCamUp;\n" +
    "uniform float uSize;\n" +
    "uniform mat4 uProj, uView;\n" +
    "varying vec2 vUV;\n" +
    "void main() {\n" +
    "  vUV = aQuad;\n" +
    "  vec3 worldPos = uCenter + uCamRight * aQuad.x * uSize + uCamUp * aQuad.y * uSize;\n" +
    "  gl_Position = uProj * uView * vec4(worldPos, 1.0);\n" +
    "}\n";

  var GLOW_FS =
    "precision mediump float;\n" +
    "varying vec2 vUV;\n" +
    "uniform vec3 uColor;\n" +
    "uniform float uOpacity;\n" +
    "void main() {\n" +
    "  float d = length(vUV);\n" +
    "  float a = smoothstep(1.0, 0.0, d) * uOpacity;\n" +
    "  gl_FragColor = vec4(uColor, a);\n" +
    "}\n";

  var CORRIDOR_LENGTH = 100;
  var ARCH_Z = [18, 40, 62, 84];
  var WIRE_POINTS = 56;
  var WIRE_Y = 0.42;

  var FAULTS = {
    "container-kill": { z: 92, toFail: 13.97, toRecover: 23.54, mode: "snap" },
    "budget-exhaustion": { z: 92, toFail: 0.16, toRecover: 25.47, mode: "vanish" },
    "network-partition": { z: 92, toFail: 90.0, toRecover: 4.4, mode: "slacken" }
  };

  function Corridor(canvas) {
    this.canvas = canvas;
    this.gl = null;
    this.ready = false;
    this.progress = 0; // 0..1 across the pinned 3-beat stage
    this.activeFault = null; // { id, t0, mode, toFail, toRecover }
    this.mouse = { x: 0, y: 0 };
    this.trail = [];
    this.onReadout = null;
    try {
      this.gl = canvas.getContext("webgl", { alpha: true, antialias: true, premultipliedAlpha: true }) ||
                canvas.getContext("experimental-webgl", { alpha: true, antialias: true });
    } catch (e) { this.gl = null; }
    if (!this.gl) return;
    try {
      this._init();
      this.ready = true;
    } catch (e) {
      this.ready = false;
      if (window.console) console.warn("Corridor init failed, falling back:", e);
    }
  }

  Corridor.prototype._init = function () {
    var gl = this.gl;
    this.progFlat = makeProgram(gl, SURFACE_VS, SURFACE_FS);
    this.progRibbon = makeProgram(gl, RIBBON_VS, RIBBON_FS);
    this.progGlow = makeProgram(gl, GLOW_VS, GLOW_FS);

    this.locFlat = {
      pos: gl.getAttribLocation(this.progFlat, "aPosition"),
      proj: gl.getUniformLocation(this.progFlat, "uProj"),
      view: gl.getUniformLocation(this.progFlat, "uView"),
      color: gl.getUniformLocation(this.progFlat, "uColor"),
      light: gl.getUniformLocation(this.progFlat, "uLightPos"),
      time: gl.getUniformLocation(this.progFlat, "uTime")
    };
    this.locRibbon = {
      pos: gl.getAttribLocation(this.progRibbon, "aPosition"),
      intensity: gl.getAttribLocation(this.progRibbon, "aIntensity"),
      proj: gl.getUniformLocation(this.progRibbon, "uProj"),
      view: gl.getUniformLocation(this.progRibbon, "uView")
    };
    this.locGlow = {
      quad: gl.getAttribLocation(this.progGlow, "aQuad"),
      center: gl.getUniformLocation(this.progGlow, "uCenter"),
      right: gl.getUniformLocation(this.progGlow, "uCamRight"),
      up: gl.getUniformLocation(this.progGlow, "uCamUp"),
      size: gl.getUniformLocation(this.progGlow, "uSize"),
      proj: gl.getUniformLocation(this.progGlow, "uProj"),
      view: gl.getUniformLocation(this.progGlow, "uView"),
      color: gl.getUniformLocation(this.progGlow, "uColor"),
      opacity: gl.getUniformLocation(this.progGlow, "uOpacity")
    };

    // Floor: a long thin quad
    var fw = 6, fz0 = -4, fz1 = CORRIDOR_LENGTH + 10;
    var floorVerts = new Float32Array([
      -fw, 0, fz0,  fw, 0, fz0,  fw, 0, fz1,
      -fw, 0, fz0,  fw, 0, fz1,  -fw, 0, fz1
    ]);
    this.floorBuf = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, this.floorBuf);
    gl.bufferData(gl.ARRAY_BUFFER, floorVerts, gl.STATIC_DRAW);

    // Walls: two vertical quads
    var wh = 4.2;
    function wallVerts(x) {
      return new Float32Array([
        x, 0, fz0,  x, wh, fz0,  x, wh, fz1,
        x, 0, fz0,  x, wh, fz1,  x, 0, fz1
      ]);
    }
    this.wallLBuf = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, this.wallLBuf);
    gl.bufferData(gl.ARRAY_BUFFER, wallVerts(-fw), gl.STATIC_DRAW);
    this.wallRBuf = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, this.wallRBuf);
    gl.bufferData(gl.ARRAY_BUFFER, wallVerts(fw), gl.STATIC_DRAW);

    // Archways: thin vertical bars on each wall at fixed z
    var archVerts = [];
    ARCH_Z.forEach(function (z) {
      [-fw + 0.05, fw - 0.05].forEach(function (x) {
        archVerts.push(
          x, 0, z - 0.12,  x, wh * 0.78, z - 0.12,  x, wh * 0.78, z + 0.12,
          x, 0, z - 0.12,  x, wh * 0.78, z + 0.12,  x, 0, z + 0.12
        );
      });
    });
    this.archBuf = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, this.archBuf);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(archVerts), gl.STATIC_DRAW);
    this.archVertCount = archVerts.length / 3;

    // Wire ribbon: dynamic buffer, rebuilt per frame
    this.wireBuf = gl.createBuffer();
    this.wireVerts = new Float32Array(WIRE_POINTS * 2 * 4); // x,y,z,intensity per vertex, 2 verts/point
    this.wireIndexCount = (WIRE_POINTS - 1) * 6;
    var idx = new Uint16Array(this.wireIndexCount);
    for (var i = 0; i < WIRE_POINTS - 1; i++) {
      var a = i * 2, b = i * 2 + 1, c = (i + 1) * 2, d = (i + 1) * 2 + 1;
      idx.set([a, b, c, b, d, c], i * 6);
    }
    this.wireIdxBuf = gl.createBuffer();
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, this.wireIdxBuf);
    gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, idx, gl.STATIC_DRAW);
    gl.bindBuffer(gl.ARRAY_BUFFER, this.wireBuf);
    gl.bufferData(gl.ARRAY_BUFFER, this.wireVerts.byteLength, gl.DYNAMIC_DRAW);

    // Ambient dust motes: a fixed set of slow-drifting glow points for depth
    this.dust = [];
    for (var di = 0; di < 36; di++) {
      this.dust.push({
        x: (Math.random() * 2 - 1) * 5.2,
        y: Math.random() * 3.6,
        z0: Math.random() * CORRIDOR_LENGTH,
        speed: 0.25 + Math.random() * 0.35,
        size: 0.035 + Math.random() * 0.05
      });
    }

    // Glow quad (shared unit quad for dot + trail)
    this.quadBuf = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, this.quadBuf);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1,-1, 1,-1, -1,1, 1,-1, 1,1, -1,1]), gl.STATIC_DRAW);

    this.projMat = mat4.create();
    this.viewMat = mat4.create();
    this._resize();
  };

  Corridor.prototype._resize = function () {
    var gl = this.gl, c = this.canvas;
    var dpr = Math.min(window.devicePixelRatio || 1, 2);
    var w = c.clientWidth, h = c.clientHeight;
    if (w === 0 || h === 0) return;
    c.width = Math.round(w * dpr);
    c.height = Math.round(h * dpr);
    gl.viewport(0, 0, c.width, c.height);
    mat4.perspective(this.projMat, 0.95, w / h, 0.1, 160);
  };

  Corridor.prototype.setProgress = function (p) { this.progress = Math.max(0, Math.min(1, p)); };
  Corridor.prototype.setMouse = function (nx, ny) { this.mouse.x = nx; this.mouse.y = ny; };

  Corridor.prototype.triggerFault = function (id) {
    var def = FAULTS[id];
    if (!def) return;
    this.activeFault = { id: id, t0: performance.now() / 1000, def: def };
  };

  // wire displacement at a given z, given elapsed seconds since a fault started at faultZ
  function wireOffset(z, fault, nowT) {
    if (!fault) return 0;
    var dz = z - fault.def.z;
    var influence = Math.exp(-(dz * dz) / 90); // spatial falloff
    if (influence < 0.01) return 0;
    var t = nowT - fault.t0;
    if (t < 0) return 0;
    // compressed replay: map real seconds into a short, legible animation
    var compressedFail = Math.min(1.1, Math.log(1 + fault.def.toFail) * 0.55);
    var compressedRecover = Math.min(1.6, Math.log(1 + fault.def.toRecover) * 0.5);
    var total = compressedFail + compressedRecover;
    if (t > total + 0.3) return 0;
    var amp = 0;
    if (fault.def.mode === "snap") {
      // damped oscillation kicking off at t=compressedFail
      if (t < compressedFail) { amp = -t / compressedFail * 0.15; }
      else {
        var tt = t - compressedFail;
        amp = 1.1 * Math.exp(-3.2 * tt) * Math.sin(14 * tt);
      }
    } else if (fault.def.mode === "vanish") {
      if (t < compressedFail) amp = -1.3 * (t / compressedFail);
      else {
        var tt2 = t - compressedFail;
        amp = -1.3 * Math.exp(-5 * tt2);
      }
    } else if (fault.def.mode === "slacken") {
      var sag = Math.sin(Math.min(1, t / total) * Math.PI) * 0.9;
      amp = sag;
    }
    return amp * influence;
  }

  Corridor.prototype._updateReadout = function (nowT) {
    if (!this.onReadout) return;
    var f = this.activeFault;
    if (!f) { this.onReadout(""); return; }
    var t = nowT - f.t0;
    var compressedFail = Math.min(1.1, Math.log(1 + f.def.toFail) * 0.55);
    var compressedRecover = Math.min(1.6, Math.log(1 + f.def.toRecover) * 0.5);
    var total = compressedFail + compressedRecover;
    if (t < 0) { this.onReadout(""); return; }
    if (t <= compressedFail) {
      this.onReadout("failing... real run: " + f.def.toFail.toFixed(2) + "s to fail");
    } else if (t <= total) {
      this.onReadout("recovering... real run: " + f.def.toRecover.toFixed(2) + "s to recover");
    } else if (t <= total + 0.3) {
      this.onReadout("back up. (" + f.def.toFail.toFixed(2) + "s to fail, " + f.def.toRecover.toFixed(2) + "s to recover)");
    } else {
      this.onReadout("");
      this.activeFault = null;
    }
  };

  Corridor.prototype.draw = function () {
    if (!this.ready) return;
    var gl = this.gl;
    this._resize();
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    gl.enable(gl.DEPTH_TEST);
    gl.disable(gl.BLEND);

    var nowT = performance.now() / 1000;
    this._updateReadout(nowT);

    var camZ = this.progress * (CORRIDOR_LENGTH - 14);
    var sway = Math.sin(nowT * 0.35) * 0.055;
    var bob = Math.sin(nowT * 0.5) * 0.04;
    var eye = [sway, 1.55 + bob, camZ];
    var center = [sway + this.mouse.x * 1.2, 1.55 + bob - this.mouse.y * 0.5, camZ + 10];
    mat4.lookAt(this.viewMat, eye, center, [0, 1, 0]);
    var lightPos = [this.mouse.x * 3, 2.2, camZ + 6];

    // floor + walls
    gl.useProgram(this.progFlat);
    gl.uniformMatrix4fv(this.locFlat.proj, false, this.projMat);
    gl.uniformMatrix4fv(this.locFlat.view, false, this.viewMat);
    gl.uniform3fv(this.locFlat.light, lightPos);
    gl.uniform1f(this.locFlat.time, nowT);
    gl.enableVertexAttribArray(this.locFlat.pos);

    gl.uniform3f(this.locFlat.color, 0.07, 0.075, 0.09);
    gl.bindBuffer(gl.ARRAY_BUFFER, this.floorBuf);
    gl.vertexAttribPointer(this.locFlat.pos, 3, gl.FLOAT, false, 0, 0);
    gl.drawArrays(gl.TRIANGLES, 0, 6);

    gl.uniform3f(this.locFlat.color, 0.06, 0.065, 0.08);
    gl.bindBuffer(gl.ARRAY_BUFFER, this.wallLBuf);
    gl.vertexAttribPointer(this.locFlat.pos, 3, gl.FLOAT, false, 0, 0);
    gl.drawArrays(gl.TRIANGLES, 0, 6);
    gl.bindBuffer(gl.ARRAY_BUFFER, this.wallRBuf);
    gl.vertexAttribPointer(this.locFlat.pos, 3, gl.FLOAT, false, 0, 0);
    gl.drawArrays(gl.TRIANGLES, 0, 6);

    // archways: brighten near camera
    var minDist = 999, nearestArch = -1;
    ARCH_Z.forEach(function (z, i) { var d = Math.abs(z - camZ); if (d < minDist) { minDist = d; nearestArch = i; } });
    for (var ai = 0; ai < ARCH_Z.length; ai++) {
      var glow = Math.max(0, 1 - Math.abs(ARCH_Z[ai] - camZ) / 14);
      gl.uniform3f(this.locFlat.color, 0.18 + glow * 0.5, 0.22 + glow * 0.45, 0.28 + glow * 0.4);
      gl.bindBuffer(gl.ARRAY_BUFFER, this.archBuf);
      gl.vertexAttribPointer(this.locFlat.pos, 3, gl.FLOAT, false, 0, 0);
      gl.drawArrays(gl.TRIANGLES, ai * 12, 12);
    }

    // wire ribbon
    var verts = this.wireVerts;
    var fw = 0.025;
    for (var i = 0; i < WIRE_POINTS; i++) {
      var z = (i / (WIRE_POINTS - 1)) * CORRIDOR_LENGTH;
      var off = wireOffset(z, this.activeFault, nowT);
      var y = WIRE_Y + off * 0.5;
      var intensity = Math.min(1.6, Math.abs(off) * 1.3);
      var base = i * 8;
      verts[base] = -fw; verts[base+1] = y; verts[base+2] = z; verts[base+3] = intensity;
      verts[base+4] = fw; verts[base+5] = y; verts[base+6] = z; verts[base+7] = intensity;
    }
    gl.useProgram(this.progRibbon);
    gl.uniformMatrix4fv(this.locRibbon.proj, false, this.projMat);
    gl.uniformMatrix4fv(this.locRibbon.view, false, this.viewMat);
    gl.bindBuffer(gl.ARRAY_BUFFER, this.wireBuf);
    gl.bufferSubData(gl.ARRAY_BUFFER, 0, verts);
    var stride = 16;
    gl.enableVertexAttribArray(this.locRibbon.pos);
    gl.vertexAttribPointer(this.locRibbon.pos, 3, gl.FLOAT, false, stride, 0);
    gl.enableVertexAttribArray(this.locRibbon.intensity);
    gl.vertexAttribPointer(this.locRibbon.intensity, 1, gl.FLOAT, false, stride, 12);
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, this.wireIdxBuf);
    gl.drawElements(gl.TRIANGLES, this.wireIndexCount, gl.UNSIGNED_SHORT, 0);

    // dot + trail (additive glow)
    var dotZ = camZ + 9;
    var dotOff = wireOffset(dotZ, this.activeFault, nowT);
    var dotY = WIRE_Y + dotOff * 0.5 + 0.08;
    this.trail.push([dotZ, dotY]);
    if (this.trail.length > 22) this.trail.shift();

    gl.enable(gl.BLEND);
    gl.blendFunc(gl.SRC_ALPHA, gl.ONE);
    gl.depthMask(false);
    gl.useProgram(this.progGlow);
    gl.uniformMatrix4fv(this.locGlow.proj, false, this.projMat);
    gl.uniformMatrix4fv(this.locGlow.view, false, this.viewMat);
    var vm = this.viewMat;
    var camRight = [vm[0], vm[4], vm[8]];
    var camUp = [vm[1], vm[5], vm[9]];
    gl.uniform3fv(this.locGlow.right, camRight);
    gl.uniform3fv(this.locGlow.up, camUp);
    gl.bindBuffer(gl.ARRAY_BUFFER, this.quadBuf);
    gl.enableVertexAttribArray(this.locGlow.quad);
    gl.vertexAttribPointer(this.locGlow.quad, 2, gl.FLOAT, false, 0, 0);

    // ambient dust: faint, slow-drifting motes for depth
    for (var dj = 0; dj < this.dust.length; dj++) {
      var m = this.dust[dj];
      var mz = (m.z0 + nowT * m.speed) % CORRIDOR_LENGTH;
      var distToCam = mz - camZ;
      if (distToCam < 0.5 || distToCam > 45) continue;
      var fade = Math.min(1, (45 - distToCam) / 20) * Math.min(1, distToCam / 3);
      gl.uniform3f(this.locGlow.center, m.x, m.y, mz);
      gl.uniform1f(this.locGlow.size, m.size);
      gl.uniform3f(this.locGlow.color, 0.75, 0.8, 0.95);
      gl.uniform1f(this.locGlow.opacity, fade * 0.22);
      gl.drawArrays(gl.TRIANGLES, 0, 6);
    }

    var dotColor = this.activeFault && Math.abs(wireOffset(dotZ, this.activeFault, nowT)) > 0.55 ? [1, 0.38, 0.38] : [1, 0.68, 0.55];
    for (var ti = 0; ti < this.trail.length; ti++) {
      var frac = ti / this.trail.length;
      gl.uniform3f(this.locGlow.center, 0, this.trail[ti][1], this.trail[ti][0]);
      gl.uniform1f(this.locGlow.size, 0.16 * frac + 0.05);
      gl.uniform3f(this.locGlow.color, dotColor[0], dotColor[1], dotColor[2]);
      gl.uniform1f(this.locGlow.opacity, frac * 0.35);
      gl.drawArrays(gl.TRIANGLES, 0, 6);
    }
    gl.uniform3f(this.locGlow.center, 0, dotY, dotZ);
    gl.uniform1f(this.locGlow.size, 0.42);
    gl.uniform3f(this.locGlow.color, dotColor[0], dotColor[1], dotColor[2]);
    gl.uniform1f(this.locGlow.opacity, 0.9);
    gl.drawArrays(gl.TRIANGLES, 0, 6);

    gl.depthMask(true);
    gl.disable(gl.BLEND);
  };

  window.TripwireCorridor = Corridor;
})();
