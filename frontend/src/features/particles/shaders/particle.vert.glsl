attribute vec3 aScatter;
attribute vec3 aVortex;
attribute vec3 aScan;
attribute float aSize;
attribute float aBright;
attribute float aSeed;
attribute float aTone;
attribute float aHighlight;

uniform float uTime;
uniform float uReveal;
uniform float uProgress;
uniform float uMorph;
uniform float uScan;
uniform vec2 uMouse;
uniform float uPixelRatio;
uniform float uMotion;
uniform vec2 uOffset;
uniform float uSphereScale;

varying float vBright;
varying float vSeed;
varying float vDepth;
varying float vTone;
varying float vHighlight;
varying float vReveal;

float easeOutCubic(float t) {
  float inv = 1.0 - t;
  return 1.0 - inv * inv * inv;
}

float easeInOutCubic(float t) {
  return t < 0.5 ? 4.0 * t * t * t : 1.0 - pow(-2.0 * t + 2.0, 3.0) / 2.0;
}

vec3 rotateY(vec3 p, float angle) {
  float c = cos(angle);
  float s = sin(angle);
  return vec3(c * p.x + s * p.z, p.y, -s * p.x + c * p.z);
}

vec3 rotateX(vec3 p, float angle) {
  float c = cos(angle);
  float s = sin(angle);
  return vec3(p.x, c * p.y - s * p.z, s * p.y + c * p.z);
}

vec3 rotateZ(vec3 p, float angle) {
  float c = cos(angle);
  float s = sin(angle);
  return vec3(c * p.x - s * p.y, s * p.x + c * p.y, p.z);
}

void main() {
  float delay = aSeed * 0.28;
  float local = clamp((uProgress - delay) / max(0.0001, 1.0 - delay), 0.0, 1.0);
  local = easeOutCubic(local);

  float morphDelay = aSeed * 0.16;
  float morph = clamp((uMorph - morphDelay) / max(0.0001, 1.0 - morphDelay), 0.0, 1.0);
  morph = easeInOutCubic(morph);

  float scanDelay = aSeed * 0.18;
  float scan = clamp((uScan - scanDelay) / max(0.0001, 1.0 - scanDelay), 0.0, 1.0);
  scan = easeInOutCubic(scan);

  float t = uTime * uMotion;
  vec3 scatterPos = aScatter;
  scatterPos += vec3(
    sin(t * (0.27 + aSeed * 0.33) + aSeed * 14.0),
    cos(t * (0.23 + aSeed * 0.29) + aSeed * 9.5),
    sin(t * 0.19 + aSeed * 18.0)
  ) * 0.09 * (1.0 - local) * uMotion;

  vec3 spherePos = position;
  vec3 formed = mix(scatterPos, spherePos, local);

  float n1 = sin(t * 0.58 + aSeed * 17.3 + spherePos.y * 3.1);
  float n2 = cos(t * 0.49 + aSeed * 11.7 + spherePos.x * 2.6);
  float n3 = sin(t * 0.41 + aSeed * 23.9 + spherePos.z * 2.8);
  formed += vec3(n1, n2, n3) * mix(0.03, 0.015, local) * uMotion;

  float rotY = t * 0.16 * (1.0 - morph);
  float rotX = sin(t * 0.12) * 0.11 * (1.0 - morph);
  formed = rotateY(formed, rotY);
  formed = rotateX(formed, rotX);
  formed *= uSphereScale;

  vec3 vortexPos = aVortex;
  float flow = t * (0.18 + aSeed * 0.16);
  vortexPos.x += sin(flow + aSeed * 8.0) * 0.045;
  vortexPos.y += cos(flow * 0.85 + aSeed * 6.0) * 0.03;
  vortexPos += vec3(n1, n2, n3) * 0.02 * uMotion;

  vec3 pos = mix(formed, vortexPos, morph);
  vec3 arc = normalize(cross(formed, vortexPos) + vec3(0.0001));
  pos += arc * sin(morph * 3.14159265) * (0.18 + aSeed * 0.16) * (1.0 - scan);

  vec3 scanPos = aScan;
  float orbit = t * (0.14 + aSeed * 0.1);
  scanPos = rotateZ(scanPos, orbit * 0.22);
  scanPos += vec3(n1, n2, n3) * 0.028 * uMotion;
  vec3 scanArc = normalize(cross(pos, scanPos) + vec3(0.0001));
  vec3 toScan = mix(pos, scanPos, scan);
  toScan += scanArc * sin(scan * 3.14159265) * (0.16 + aSeed * 0.12);
  pos = toScan;

  pos.xy += uOffset * (1.0 - morph) * (1.0 - scan);
  pos.x += uMouse.x * (0.08 + pos.z * 0.03) * uMotion;
  pos.y += uMouse.y * (0.06 + pos.z * 0.02) * uMotion;

  vec4 mvPosition = modelViewMatrix * vec4(pos, 1.0);
  gl_Position = projectionMatrix * mvPosition;

  float depth = clamp((-mvPosition.z - 1.6) / 3.4, 0.0, 1.0);
  float rim = pow(1.0 - abs(normalize(pos + vec3(0.0001)).z), 1.2);
  float shellBoost = mix(0.7, 1.32, rim) * mix(1.0, 0.94, morph) * mix(1.0, 1.08, scan);
  vBright = aBright * mix(0.62, 1.18, 1.0 - depth) * shellBoost * mix(0.7, 1.05, aTone);
  vSeed = aSeed;
  vDepth = depth;
  vTone = aTone;
  vHighlight = aHighlight;
  vReveal = uReveal;

  float size = aSize * mix(1.22, 1.0, local);
  gl_PointSize = size * uPixelRatio * (9.4 / max(0.12, -mvPosition.z));
}
