#version 300 es
precision highp float;
uniform vec2 uRes, uMoon, uMouse;
uniform float uTime, uFrac, uR;
out vec4 o;

float h11(float n) { return fract(sin(n) * 43758.5453); }
float h21(vec2 p) { p = fract(p * vec2(123.34, 456.21)); p += dot(p, p + 45.32); return fract(p.x * p.y); }
float n1(float x) { float i = floor(x), f = fract(x); f = f * f * (3.0 - 2.0 * f); return mix(h11(i), h11(i + 1.0), f); }
float n2(vec2 x) { vec2 i = floor(x), f = fract(x); f = f * f * (3.0 - 2.0 * f);
  return mix(mix(h21(i), h21(i + vec2(1, 0)), f.x), mix(h21(i + vec2(0, 1)), h21(i + vec2(1, 1)), f.x), f.y); }
float fbm(vec2 p) { float a = 0.5, s = 0.0; for (int i = 0; i < 5; i++) { s += a * n2(p); p = p * 2.02 + 7.1; a *= 0.5; } return s; }

void main() {
  vec2 uv = (gl_FragCoord.xy - 0.5 * uRes) / uRes.y;
  vec2 p = (uv - vec2(0.0, 0.09)) / uR;
  float d = length(p);
  float a = atan(p.y, p.x);
  vec2 mp = p - uMoon;
  float ma = atan(mp.y, mp.x);
  float mr = 1.028 + (n1(ma * 9.0) - 0.5) * 0.012 + (n1(ma * 41.0) - 0.5) * 0.006;
  float inMoon = smoothstep(mr + 0.004, mr - 0.004, length(mp));

  float mu = sqrt(max(0.0, 1.0 - d * d));
  float gran = 0.85 + 0.3 * fbm(p * 18.0 + uTime * 0.05);
  vec3 photo = mix(vec3(1.0, 0.36, 0.22), vec3(1.0, 0.93, 0.88), pow(mu, 0.6)) * (0.35 + 0.65 * pow(mu, 0.5)) * gran;
  float disk = smoothstep(1.0, 0.996, d);

  float rim = max(0.0, d - 1.0);
  float chromo = exp(-rim * 70.0) * step(0.999, d);
  float prom = smoothstep(0.62, 0.85, fbm(vec2(a * 6.0, rim * 18.0 - uTime * 0.08))) * exp(-rim * 14.0) * step(1.0, d);

  float rays = fbm(vec2(a * 5.0, 0.6) + vec2(0.0, uTime * 0.02));
  float fine = fbm(vec2(a * 22.0, log(max(d, 1.0)) * 1.5 - uTime * 0.03));
  float eq = 0.55 + 0.45 * abs(cos(a));
  float corona = pow(max(d, 1.0), -3.2) * (0.35 + 1.3 * rays * rays) * (0.7 + 0.6 * fine) * eq * step(1.0, d);
  corona += pow(max(d, 1.0), -7.0) * 0.8 * step(1.0, d);

  vec3 sun = photo * disk * 9.0;
  vec3 halo = vec3(1.0, 0.18, 0.1) * chromo * 2.2 + vec3(1.0, 0.12, 0.06) * prom * 1.4;
  vec3 cor = mix(vec3(1.0, 0.42, 0.32), vec3(1.0, 0.86, 0.8), smoothstep(1.6, 1.0, d)) * corona * 1.1;
  vec3 scene = (sun + halo + cor) * (1.0 - inMoon);

  vec2 dir = length(uMoon) > 0.0001 ? -normalize(uMoon) : vec2(1.0, 0.0);
  vec2 bead = dir * 1.0;
  float near = smoothstep(0.08, 0.0, uFrac) * step(0.0001, uFrac);
  float bd = length(p - bead);
  float spike = exp(-abs((p - bead).x) * 90.0) * exp(-abs((p - bead).y) * 3.0) + exp(-abs((p - bead).y) * 90.0) * exp(-abs((p - bead).x) * 3.0);
  scene += vec3(1.0, 0.9, 0.86) * near * (exp(-bd * 28.0) * 6.0 + exp(-bd * 5.0) * 0.8 + spike * 0.6);
  float glare = uFrac * (exp(-max(0.0, d - 0.8) * 2.2) * 1.4 + exp(-d * 0.7) * 0.35);
  scene += vec3(1.0, 0.42, 0.3) * glare;
  vec2 dm = uv - uMouse;
  scene += vec3(1.0, 0.3, 0.2) * exp(-dot(dm, dm) * 40.0) * 0.06 * (0.2 + (1.0 - uFrac));
  float expo = 1.0 / (0.12 + uFrac * 2.6);
  vec3 col = 1.0 - exp(-scene * expo * 0.35);
  col += (h21(gl_FragCoord.xy + fract(uTime) * 77.0) - 0.5) * 0.014;
  o = vec4(max(col, 0.0) + vec3(0.01, 0.005, 0.005), 1.0);
}
