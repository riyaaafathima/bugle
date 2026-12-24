precision highp float;

uniform vec3 uColorA;
uniform vec3 uColorB;
uniform vec3 uColorC;

varying float vBright;
varying float vSeed;
varying float vDepth;
varying float vTone;
varying float vHighlight;
varying float vReveal;

void main() {
  vec2 uv = gl_PointCoord - vec2(0.5);
  float dist = length(uv);
  if (dist > 0.5) {
    discard;
  }

  float core = smoothstep(0.5, 0.07, dist);
  float glow = exp(-dist * 7.6);
  float alpha = (core * 0.74 + glow * 0.3) * vBright * vReveal;

  vec3 color = mix(uColorC, uColorB, clamp(vTone * 0.8 + vSeed * 0.2, 0.0, 1.0));
  color = mix(color, uColorA, clamp(vHighlight * 0.92 + vTone * 0.28 + vBright * 0.18, 0.0, 1.0));
  color += uColorA * glow * 0.2 * (0.5 + vHighlight * 0.5);
  color *= mix(1.02, 0.76, vDepth);

  gl_FragColor = vec4(color, alpha);
}
