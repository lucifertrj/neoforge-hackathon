#version 300 es
precision highp float;
uniform vec2 uRes, uMouse, uPar;
uniform float uTime, uPhase, uDive, uEnergy, uLift, uZoom, uIntro;
out vec4 o;

const float RIN = 2.6;
const float ROUT = 12.0;
const vec3 ACCENT = vec3(0.890, 0.263, 0.184);

float h21(vec2 p) { p = fract(p * vec2(123.34, 456.21)); p += dot(p, p + 45.32); return fract(p.x * p.y); }
float h31(vec3 p) { p = fract(p * 0.3183099 + 0.1); p *= 17.0; return fract(p.x * p.y * p.z * (p.x + p.y + p.z)); }
float noise(vec3 x) {
  vec3 i = floor(x), f = fract(x);
  f = f * f * (3.0 - 2.0 * f);
  return mix(mix(mix(h31(i), h31(i + vec3(1,0,0)), f.x), mix(h31(i + vec3(0,1,0)), h31(i + vec3(1,1,0)), f.x), f.y),
             mix(mix(h31(i + vec3(0,0,1)), h31(i + vec3(1,0,1)), f.x), mix(h31(i + vec3(0,1,1)), h31(i + vec3(1,1,1)), f.x), f.y), f.z);
}
float fbm(vec3 p) { float a = 0.5, s = 0.0; for (int i = 0; i < 4; i++) { s += a * noise(p); p = p * 2.07 + 3.1; a *= 0.5; } return s; }
float n2(vec2 x) { vec2 i = floor(x), f = fract(x); f = f * f * (3.0 - 2.0 * f);
  return mix(mix(h21(i), h21(i + vec2(1, 0)), f.x), mix(h21(i + vec2(0, 1)), h21(i + vec2(1, 1)), f.x), f.y); }
float fbm2(vec2 p) { float a = 0.5, s = 0.0; for (int i = 0; i < 3; i++) { s += a * n2(p); p = p * 2.1 + 5.3; a *= 0.5; } return s; }

vec3 hot(float x) {
  x = max(x, 0.0);
  vec3 c0 = vec3(0.22, 0.012, 0.006), c1 = ACCENT, c2 = vec3(1.0, 0.62, 0.48), c3 = vec3(1.0, 0.96, 0.93);
  if (x < 0.35) return mix(c0, c1, x / 0.35);
  if (x < 0.75) return mix(c1, c2, (x - 0.35) / 0.4);
  return mix(c2, c3, min(1.0, (x - 0.75) / 0.5));
}

float beaming(vec3 q, vec3 v, float r) {
  vec3 vel = normalize(vec3(-q.z, 0.0, q.x));
  float beta = 0.55 * sqrt(RIN / r);
  float g = sqrt(1.0 - beta * beta) / (1.0 - beta * dot(vel, -v));
  return pow(g, 3.0);
}

vec4 disk(vec3 q, vec3 v, float heat) {
  float r = length(q.xz);
  if (r < RIN * 0.94 || r > ROUT) return vec4(0.0);
  float a = atan(q.z, q.x);
  float ang = a - uPhase * pow(r, -1.5) * 5.0;
  vec2 cs = vec2(cos(ang), sin(ang));
  // long arcs: low frequency along the orbit, high across it
  float arcs = fbm(vec3(r * 3.4 - uPhase * 0.22, cs * 1.5));
  float fil = noise(vec3(r * 16.0 - uPhase * 0.6, cs * 2.4));
  float lanes = 0.55 + 0.45 * sin(r * 26.0 + arcs * 11.0);
  float dens = arcs * arcs * 2.6 * (0.5 + 0.5 * fil) * lanes;
  float prof = smoothstep(RIN * 0.94, RIN * 1.06, r) * pow(smoothstep(ROUT, RIN * 1.3, r), 1.5);
  dens = clamp(dens * prof, 0.0, 1.0);

  float T = pow(RIN / r, 1.15);
  float boost = beaming(q, v, r);

  vec2 cell = vec2(log(r) * 46.0 - uPhase * 1.5, ang * 34.0);
  float sp = h21(floor(cell));
  float spark = smoothstep(0.972, 1.0, sp) * smoothstep(0.38, 0.0, length(fract(cell) - 0.5)) * prof;

  float I = T * boost * (1.0 + uEnergy * 0.7 + heat * 1.4);
  vec3 col = hot(I * 0.85) * dens * I * 1.7;
  col += hot(1.3) * spark * boost * (0.9 + heat * 5.0 + uEnergy * 1.5);
  return vec4(col, dens * 0.92);
}

vec3 stars(vec3 d) {
  vec2 sp = vec2(atan(d.z, d.x), asin(clamp(d.y, -1.0, 1.0)));
  vec3 c = vec3(0.0);
  for (int i = 0; i < 2; i++) {
    float sc = i == 0 ? 170.0 : 430.0;
    vec2 g = sp * sc, id = floor(g), f = fract(g) - 0.5;
    float r = h21(id + float(i) * 31.7);
    if (r > 0.94) {
      vec2 off = (vec2(h21(id + 4.1), h21(id + 9.3)) - 0.5) * 0.5;
      float k = exp(-dot(f - off, f - off) * 90.0) * (r - 0.94) * 16.0;
      float tw = 0.65 + 0.35 * sin(uTime * (1.0 + r * 3.0) + r * 40.0);
      c += mix(vec3(1.0, 0.6, 0.52), vec3(1.0, 0.95, 0.93), h21(id + 2.2)) * k * tw;
    }
  }
  return c;
}

// slow silk sheets of light with a thin prismatic edge (lensed with the stars)
vec3 ribbons(vec3 d) {
  vec2 s = vec2(atan(d.x, d.z), d.y);
  float w = fbm2(s * vec2(1.1, 1.6) + vec2(uTime * 0.012, -uTime * 0.008));
  float f = s.y * 1.9 - s.x * 0.85 + w * 1.7 + uTime * 0.01;
  vec3 c;
  for (int k = 0; k < 3; k++) {
    float ff = f + float(k - 1) * 0.006;
    c[k] = pow(0.5 + 0.5 * sin(ff * 7.5), 26.0);
  }
  float body = pow(0.5 + 0.5 * sin(f * 7.5 - 0.35), 5.0);
  float mask = smoothstep(0.25, 0.75, fbm2(s * 2.3 + 11.0 + uTime * 0.01));
  return (vec3(0.62, 0.52, 0.5) * body * 0.075 + vec3(c.r, c.g * 0.92, c.b * 1.1) * 0.09) * mask;
}

// dust motes in front of everything, three parallax layers
vec3 dust(vec2 uv) {
  vec3 c = vec3(0.0);
  for (int i = 0; i < 3; i++) {
    float L = float(i);
    float sc = 7.0 + L * 6.0;
    vec2 q = uv * sc + uPar * (0.5 + L * 0.9) + vec2(uTime * 0.02 * (1.0 + L), -uTime * 0.012);
    vec2 id = floor(q), f = fract(q) - 0.5;
    float h = h21(id + L * 13.1);
    if (h > 0.93) {
      vec2 off = (vec2(h21(id + 1.7), h21(id + 5.3)) - 0.5) * 0.6;
      float size = 0.05 + 0.05 * (2.0 - L);
      float k = smoothstep(size, size * 0.15, length(f - off));
      c += vec3(1.0, 0.9, 0.86) * k * (h - 0.93) * 9.0 * (0.55 + 0.45 * sin(uTime * 1.3 + h * 60.0));
    }
  }
  return c * 0.3;
}

void main() {
  vec2 uv0 = (gl_FragCoord.xy - 0.5 * uRes) / uRes.y;
  vec2 uv = uv0;

  // the cursor is a small lens of its own
  vec2 dm = uv - uMouse;
  float lm = length(dm);
  float heat = exp(-lm * lm * 26.0);
  uv -= dm * 0.05 * exp(-lm * lm * 70.0);
  uv *= mix(uZoom, 1.0, uDive) * mix(1.0, 3.6, uIntro);
  uv.y -= uLift * (1.0 - uDive) * (1.0 - uIntro);

  float e = uDive;
  vec3 P = vec3(-RIN * 1.3, 0.0, 0.0);
  float pitch = 0.15 + uPar.y * 0.04;
  float yaw = uPar.x * 0.1;
  vec3 ro0 = 24.0 * vec3(sin(yaw) * cos(pitch), sin(pitch), -cos(yaw) * cos(pitch));
  float k = pow(e, 1.35);
  vec3 ro = mix(ro0, P + normalize(ro0 - P) * 0.35, k);
  vec3 tgt = mix(vec3(0.0), P, smoothstep(0.0, 0.45, e));
  vec3 fw = normalize(tgt - ro);
  vec3 rt = normalize(cross(vec3(0.0, 1.0, 0.0), fw));
  vec3 up = cross(fw, rt);
  float roll = -0.11 - e * 0.3;
  vec2 ruv = mat2(cos(roll), -sin(roll), sin(roll), cos(roll)) * uv;
  vec3 rd = normalize(fw * 1.6 + ruv.x * rt + ruv.y * up);

  vec3 col = vec3(0.0);
  float T = 1.0, ring = 0.0;
  bool captured = false;
  vec3 p = ro, v = rd;
  float b = length(cross(ro, rd));

  for (int i = 0; i < 160; i++) {
    float r = length(p);
    if (r < 1.0) { captured = true; break; }
    float dt = r < 12.0 ? clamp(0.05 * r, 0.012, 0.6) : 0.09 * r;
    vec3 hh = cross(p, v);
    vec3 nv = normalize(v - 1.5 * dot(hh, hh) * p / pow(r, 5.0) * dt);
    vec3 np = p + nv * dt;
    if (p.y * np.y < 0.0) {
      vec3 q = p + (np - p) * (p.y / (p.y - np.y));
      vec4 d = disk(q, nv, heat);
      col += T * d.rgb;
      T *= 1.0 - d.a;
      if (T < 0.01) break;
    }
    float rr = length(p.xz);
    if (rr > RIN * 0.9 && rr < ROUT) {
      float gl = exp(-abs(p.y) * 4.5) * pow(RIN / rr, 2.2) * smoothstep(RIN * 0.9, RIN * 1.2, rr);
      col += T * hot(0.55 + uEnergy * 0.3) * gl * dt * (0.05 + uEnergy * 0.05 + e * 0.6) * beaming(p, nv, rr);
    }
    ring += exp(-pow((r - 1.52) * 7.0, 2.0)) * dt;
    p = np; v = nv;
    if (r > 40.0) break;
  }

  if (!captured) col += T * (stars(v) + ribbons(v));
  col += ring * hot(0.9) * (0.06 + uEnergy * 0.12) * (captured ? 0.2 : 1.0);
  if (!captured) col += ACCENT * exp(-b * 0.32) * (0.05 + uEnergy * 0.08) * (1.0 - e);
  col += dust(uv0) * (1.0 - e);
  col *= 1.0 + uEnergy * 0.5;
  col = clamp((col * (2.51 * col + 0.03)) / (col * (2.43 * col + 0.59) + 0.14), 0.0, 1.0);
  float fl = smoothstep(0.64, 0.9, e);
  vec3 floodCol = mix(vec3(1.0, 0.78, 0.7), ACCENT, smoothstep(0.7, 0.95, e));
  col = mix(col, max(col, floodCol), fl);
  col = mix(col, floodCol, smoothstep(0.78, 0.95, e));
  vec2 q2 = gl_FragCoord.xy / uRes - 0.5;
  col *= 1.0 - dot(q2, q2) * 0.5 * (1.0 - e);
  col += (h21(gl_FragCoord.xy + fract(uTime) * 91.0) - 0.5) * 0.012;
  o = vec4(max(col, vec3(0.0)) + vec3(0.01, 0.005, 0.005) * (1.0 - e), 1.0);
}
