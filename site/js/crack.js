/* The "verified seal" that cracks on reveal. A small self-contained WebGL
   shader (no libraries), reused visual language from corridor.js. Falls
   back to a plain CSS badge flip if WebGL is unavailable. */
(function () {
  "use strict";

  var VS = "attribute vec2 aPos;\nvarying vec2 vUV;\nvoid main(){ vUV = aPos; gl_Position = vec4(aPos,0.0,1.0); }\n";

  var FS =
    "precision mediump float;\n" +
    "varying vec2 vUV;\n" +
    "uniform float uProgress;\n" +
    "uniform float uTime;\n" +
    "float sdSeg(vec2 p, vec2 a, vec2 b) {\n" +
    "  vec2 pa = p - a, ba = b - a;\n" +
    "  float h = clamp(dot(pa,ba)/dot(ba,ba), 0.0, 1.0);\n" +
    "  return length(pa - ba*h);\n" +
    "}\n" +
    "float seg(vec2 p, vec2 a, vec2 b, float appearAt, float prog) {\n" +
    "  float appear = smoothstep(appearAt, appearAt + 0.14, prog);\n" +
    "  return mix(1.0, sdSeg(p,a,b), appear);\n" +
    "}\n" +
    "void main() {\n" +
    "  vec2 p = vUV;\n" +
    "  float dist = length(p);\n" +
    "  if (dist > 1.0) { discard; }\n" +
    "  float prog = clamp(uProgress, 0.0, 1.0);\n" +
    "  float m = 1.0;\n" +
    "  m = min(m, seg(p, vec2(0.0,0.0), vec2(0.55,0.30), 0.10, prog));\n" +
    "  m = min(m, seg(p, vec2(0.0,0.0), vec2(-0.40,0.55), 0.18, prog));\n" +
    "  m = min(m, seg(p, vec2(0.0,0.0), vec2(0.30,-0.62), 0.14, prog));\n" +
    "  m = min(m, seg(p, vec2(0.0,0.0), vec2(-0.62,-0.20), 0.22, prog));\n" +
    "  m = min(m, seg(p, vec2(0.10,0.05), vec2(0.72,0.12), 0.32, prog));\n" +
    "  m = min(m, seg(p, vec2(-0.10,0.10), vec2(-0.22,0.82), 0.40, prog));\n" +
    "  m = min(m, seg(p, vec2(0.20,-0.12), vec2(0.80,-0.42), 0.38, prog));\n" +
    "  m = min(m, seg(p, vec2(-0.32,-0.30), vec2(-0.72,-0.70), 0.46, prog));\n" +
    "  float crackLine = smoothstep(0.0, 0.05, m);\n" +
    "  vec3 green = vec3(0.31, 0.84, 0.55);\n" +
    "  vec3 red = vec3(1.0, 0.38, 0.38);\n" +
    "  float fillMix = smoothstep(0.0, 0.9, prog);\n" +
    "  vec3 col = mix(green, red, fillMix);\n" +
    "  col *= mix(0.14, 1.0, crackLine);\n" +
    "  float ring = smoothstep(1.0, 0.86, dist);\n" +
    "  float edge = smoothstep(1.0, 0.94, dist);\n" +
    "  col *= (0.75 + 0.25 * ring);\n" +
    "  gl_FragColor = vec4(col, edge);\n" +
    "}\n";

  function compile(gl, type, src) {
    var s = gl.createShader(type);
    gl.shaderSource(s, src);
    gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) {
      throw new Error(gl.getShaderInfoLog(s));
    }
    return s;
  }

  function CrackSeal(canvas) {
    this.canvas = canvas;
    this.progress = 0;
    this.ready = false;
    var gl;
    try {
      gl = canvas.getContext("webgl") || canvas.getContext("experimental-webgl");
    } catch (e) { gl = null; }
    if (!gl) return;
    try {
      var prog = gl.createProgram();
      gl.attachShader(prog, compile(gl, gl.VERTEX_SHADER, VS));
      gl.attachShader(prog, compile(gl, gl.FRAGMENT_SHADER, FS));
      gl.linkProgram(prog);
      if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(prog));
      this.gl = gl;
      this.prog = prog;
      this.locPos = gl.getAttribLocation(prog, "aPos");
      this.locProgress = gl.getUniformLocation(prog, "uProgress");
      this.locTime = gl.getUniformLocation(prog, "uTime");
      this.buf = gl.createBuffer();
      gl.bindBuffer(gl.ARRAY_BUFFER, this.buf);
      gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1,-1, 1,-1, -1,1, 1,-1, 1,1, -1,1]), gl.STATIC_DRAW);
      this.ready = true;
    } catch (e) {
      this.ready = false;
      if (window.console) console.warn("CrackSeal init failed:", e);
    }
  }

  CrackSeal.prototype.setProgress = function (p) { this.progress = p; };

  CrackSeal.prototype.draw = function () {
    if (!this.ready) return;
    var gl = this.gl, c = this.canvas;
    var dpr = Math.min(window.devicePixelRatio || 1, 2);
    var w = c.clientWidth, h = c.clientHeight;
    if (w === 0) return;
    if (c.width !== Math.round(w * dpr)) { c.width = Math.round(w * dpr); c.height = Math.round(h * dpr); }
    gl.viewport(0, 0, c.width, c.height);
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
    gl.useProgram(this.prog);
    gl.bindBuffer(gl.ARRAY_BUFFER, this.buf);
    gl.enableVertexAttribArray(this.locPos);
    gl.vertexAttribPointer(this.locPos, 2, gl.FLOAT, false, 0, 0);
    gl.uniform1f(this.locProgress, this.progress);
    gl.uniform1f(this.locTime, performance.now() / 1000);
    gl.drawArrays(gl.TRIANGLES, 0, 6);
  };

  window.TripwireCrackSeal = CrackSeal;
})();
