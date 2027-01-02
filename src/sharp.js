// A film with half or three quarters of the width and height, drawn with the whole ones. The simplest way to do that, which a canvas takes, shows the average of the nearest dots,
// and that is fuzzy. This takes 16 dots for each one: a cubic filter that gives back a part of the contrast that the smaller size has lost. No dot
// becomes much brighter or darker than those around it, or every edge would get a bright seam.
// Measured with photographs in motion, 1280x720, sent with half the size as VP8 and 800 to 2500 kbit/s: 0.8 to 1.4 dB nearer to the original than with the
// canvas alone, and 1.7 times as much detail (0.32 to 0.33 of the original instead of 0.19 to 0.20; a film with the whole size kept 0.42). The other computer
// has no work with it. The graphics card of this one does it. Where there is none that WebGL can use, this says so, and the canvas draws as before.
// Ref: https://www.cs.utexas.edu/~fussell/courses/cs384g-fall2013/lectures/mitchell/Mitchell.pdf (cubic filters with B and C; here B = -0.8 and C = 0.9)
// Ref: https://registry.khronos.org/webgl/specs/latest/2.0/ and https://registry.khronos.org/webgl/specs/latest/1.0/#5.2 (failIfMajorPerformanceCaveat)
const CORNERS = `#version 300 es
void main() { gl_Position = vec4(vec2(gl_VertexID & 1, gl_VertexID >> 1) * 4.0 - 1.0, 0, 1); }`;
const DOT = `#version 300 es
precision highp float;
uniform sampler2D film; uniform vec2 part; uniform float high; out vec4 dot_;
const float B = -0.8, C = 0.9;
float near(float x) { return (((12.0 - 9.0 * B - 6.0 * C) * x + (-18.0 + 12.0 * B + 6.0 * C)) * x * x + 6.0 - 2.0 * B) / 6.0; }
float far(float x) { return ((((-B - 6.0 * C) * x + (6.0 * B + 30.0 * C)) * x + (-12.0 * B - 48.0 * C)) * x + 8.0 * B + 24.0 * C) / 6.0; }
vec4 row(float t) { return vec4(far(1.0 + t), near(t), near(1.0 - t), far(2.0 - t)); }
void main() {
  vec2 at = vec2(gl_FragCoord.x, high - gl_FragCoord.y) * part - 0.5, whole = floor(at);
  vec4 wide = row(at.x - whole.x), tall = row(at.y - whole.y);
  ivec2 first = ivec2(whole), last = textureSize(film, 0) - 1;
  vec3 sum = vec3(0), least = vec3(1), most = vec3(0);
  for (int r = 0; r < 4; r++) for (int c = 0; c < 4; c++) {
    vec3 one = texelFetch(film, clamp(first + ivec2(c - 1, r - 1), ivec2(0), last), 0).rgb;
    sum += one * wide[c] * tall[r];
    if ((r == 1 || r == 2) && (c == 1 || c == 2)) { least = min(least, one); most = max(most, one); }
  }
  vec3 more = (most - least) * 0.1;
  dot_ = vec4(clamp(sum, least - more, most + more), 1);
}`;

// Gives a function: picture, width, height -> a canvas with that size, or nothing when the card cannot do it (any more). STRICT: not where the processor would do it.
export function sharper(strict = true) {
  const to = new OffscreenCanvas(2, 2);
  const gl = to.getContext('webgl2', { alpha: false, antialias: false, depth: false, failIfMajorPerformanceCaveat: strict, preserveDrawingBuffer: false });
  if (!gl) return null;
  const both = gl.createProgram();
  for (const [kind, text] of [[gl.VERTEX_SHADER, CORNERS], [gl.FRAGMENT_SHADER, DOT]]) {
    const one = gl.createShader(kind);
    gl.shaderSource(one, text); gl.compileShader(one); gl.attachShader(both, one);
  }
  gl.linkProgram(both);
  if (!gl.getProgramParameter(both, gl.LINK_STATUS)) return null;
  gl.useProgram(both);
  gl.bindTexture(gl.TEXTURE_2D, gl.createTexture());
  for (const what of [gl.TEXTURE_MIN_FILTER, gl.TEXTURE_MAG_FILTER]) gl.texParameteri(gl.TEXTURE_2D, what, gl.NEAREST);
  for (const what of [gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T]) gl.texParameteri(gl.TEXTURE_2D, what, gl.CLAMP_TO_EDGE);
  const [part, high] = ['part', 'high'].map((name) => gl.getUniformLocation(both, name));
  let small = null; // a canvas on the way, for a browser that does not hand a film to the card directly
  const draw = (picture, w, h) => {
    const from = performance.now();
    const [fw, fh] = [picture.displayWidth, picture.displayHeight];
    if (gl.isContextLost()) return null;
    if (to.width !== w || to.height !== h) { to.width = w; to.height = h; gl.viewport(0, 0, w, h); }
    if (!small) {
      try { gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, picture); } catch { small = new OffscreenCanvas(fw, fh); }
      if (gl.getError()) small = new OffscreenCanvas(fw, fh);
    }
    if (small) {
      if (small.width !== fw || small.height !== fh) { small.width = fw; small.height = fh; }
      small.getContext('2d', { alpha: false }).drawImage(picture, 0, 0);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, small);
    }
    const given = performance.now();
    gl.uniform2f(part, fw / w, fh / h); gl.uniform1f(high, h);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
    const bad = gl.getError();
    draw.parts = [given - from, performance.now() - given];
    return bad ? null : to;
  };
  draw.parts = [0, 0]; // ms to hand the picture to the card, and to order the drawing. What is left is the way back to the page, and the card's own work if it was not done by then
  return draw;
}

// That it is too slow in this browser is remembered for a day. On lighthouse one picture took 60 to 96 ms, and each new view began sharp, stuttered for some seconds and then
// became blurry.
const PLACE = 'sharp-too-slow';
export function slowHere(ms) {
  try {
    if (ms) localStorage.setItem(PLACE, JSON.stringify({ ms, at: Date.now() }));
    const last = JSON.parse(localStorage.getItem(PLACE) || '{}');
    return Date.now() - last.at < 86400000 ? last.ms : 0;
  } catch { return ms || 0; } // no storage here
}

// Is it worth its time? Gives a function: ms that one picture took -> 0 while it is, else how many ms each one takes, and that stays so. The first 10 do not count: the
// card gets its program with them, which took 263 and 286 ms in two browsers. Of each 30 after that the middle one counts, so that one that waited for something else
// changes nothing. Until 2 Jan 2027 this was an average with a lid on it, which said 12 or 13 ms however slow it really was: so it did on lighthouse.
// When the first 5 that count take more than twice as long as they may, that is enough. 20 ms is half of the time that a picture has when 25 come in a second.
export function worth(most = 20, free = 10, enough = 30) {
  let [seen, off, last] = [0, 0, []];
  const one = (ms, parts = []) => {
    seen += 1;
    if (seen > free && !off) last.push([ms, ...parts]);
    const middle = () => [...last].sort((a, b) => a[0] - b[0])[last.length >> 1];
    if (last.length === enough || seen === free + 5 && !off && middle()[0] > most * 2) {
      [one.took, ...one.parts] = middle();
      last = [];
      if (one.took > most) off = Math.round(one.took);
    }
    return off;
  };
  [one.took, one.parts] = [0, []]; // ms, as measured last
  return one;
}
