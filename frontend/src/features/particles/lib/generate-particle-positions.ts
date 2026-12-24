export const DESKTOP_PARTICLE_COUNT = 6000
export const MOBILE_PARTICLE_COUNT = 2500
export const MOBILE_BREAKPOINT_PX = 768

export type ParticleAttributes = {
  count: number
  spherePositions: Float32Array
  scatterPositions: Float32Array
  vortexPositions: Float32Array
  scanPositions: Float32Array
  sizes: Float32Array
  brightness: Float32Array
  seeds: Float32Array
  tones: Float32Array
  highlights: Float32Array
}

export function getParticleCount(viewportWidth: number): number {
  return viewportWidth < MOBILE_BREAKPOINT_PX
    ? MOBILE_PARTICLE_COUNT
    : DESKTOP_PARTICLE_COUNT
}

function mulberry32(seed: number): () => number {
  let state = seed >>> 0
  return () => {
    state = (state + 0x6d2b79f5) >>> 0
    let t = state
    t = Math.imul(t ^ (t >>> 15), t | 1)
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61)
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

function randomUnitVector(rng: () => number): [number, number, number] {
  const z = rng() * 2 - 1
  const theta = rng() * Math.PI * 2
  const r = Math.sqrt(Math.max(0, 1 - z * z))
  return [r * Math.cos(theta), r * Math.sin(theta), z]
}

function organicDisplacement(x: number, y: number, z: number): number {
  return (
    Math.sin(x * 3.15 + y * 1.72) * 0.045 +
    Math.sin(y * 2.48 + z * 2.91) * 0.038 +
    Math.sin(z * 3.62 + x * 1.27) * 0.032 +
    Math.sin((x + y + z) * 4.4) * 0.018
  )
}

export function generateParticlePositions(
  count: number,
  seed = 0xb091e,
): ParticleAttributes {
  const rng = mulberry32(seed)
  const spherePositions = new Float32Array(count * 3)
  const scatterPositions = new Float32Array(count * 3)
  const vortexPositions = new Float32Array(count * 3)
  const scanPositions = new Float32Array(count * 3)
  const sizes = new Float32Array(count)
  const brightness = new Float32Array(count)
  const seeds = new Float32Array(count)
  const tones = new Float32Array(count)
  const highlights = new Float32Array(count)

  for (let i = 0; i < count; i += 1) {
    const i3 = i * 3
    const [nx, ny, nz] = randomUnitVector(rng)
    const layer = rng()

    let radius: number
    if (layer < 0.72) {
      radius = 0.92 + rng() * 0.12
    } else if (layer < 0.94) {
      radius = Math.cbrt(rng()) * 0.9
    } else {
      radius = 1.03 + rng() * 0.16
    }

    radius *= 1 + organicDisplacement(nx, ny, nz)

    const sx0 = nx * radius
    const sy0 = ny * radius
    const sz0 = nz * radius
    spherePositions[i3] = sx0
    spherePositions[i3 + 1] = sy0
    spherePositions[i3 + 2] = sz0

    const scatterRadius = 1.45 + rng() * 0.7
    const [sx, sy, sz] = randomUnitVector(rng)
    scatterPositions[i3] = sx * scatterRadius * (0.82 + rng() * 0.38)
    scatterPositions[i3 + 1] = sy * scatterRadius * (0.8 + rng() * 0.42)
    scatterPositions[i3 + 2] = sz * scatterRadius * (0.82 + rng() * 0.38)

    const arm = Math.floor(rng() * 3)
    const along = 0.22 + Math.pow(rng(), 0.78) * 0.78
    const spin =
      along * 2.55 + arm * ((Math.PI * 2) / 3) + (rng() - 0.5) * 0.55
    const rx = 0.62 + along * 1.48 + (rng() - 0.5) * 0.22
    const ry = 0.16 + along * 0.4 + (rng() - 0.5) * 0.1
    vortexPositions[i3] = Math.cos(spin) * rx + Math.sin(spin * 2.1) * 0.08
    vortexPositions[i3 + 1] =
      Math.sin(spin) * ry + Math.cos(spin * 1.6) * 0.05 + (rng() - 0.5) * 0.06
    vortexPositions[i3 + 2] = (rng() - 0.5) * 0.58

    const scanAngle = rng() * Math.PI * 2
    const scanBand = rng()
    const scanRadius =
      scanBand < 0.86 ? 1.18 + rng() * 0.28 : 1.02 + rng() * 0.14
    const scanNoise = 0.92 + rng() * 0.16
    scanPositions[i3] =
      Math.cos(scanAngle) * scanRadius * 1.42 * scanNoise +
      Math.sin(scanAngle * 2.4) * 0.06
    scanPositions[i3 + 1] =
      Math.sin(scanAngle) * scanRadius * 1.18 * scanNoise +
      Math.cos(scanAngle * 1.8) * 0.05
    scanPositions[i3 + 2] = (rng() - 0.5) * 0.42

    const sparkle = rng()
    sizes[i] = sparkle > 0.93 ? 2.15 + rng() * 1.15 : 0.95 + rng() * 1.05
    brightness[i] = 0.48 + rng() * 0.5
    seeds[i] = rng()
    tones[i] = Math.min(1, Math.max(0, (radius - 0.28) / 0.86))
    highlights[i] = sparkle > 0.935 ? 1 : 0
  }

  return {
    count,
    spherePositions,
    scatterPositions,
    vortexPositions,
    scanPositions,
    sizes,
    brightness,
    seeds,
    tones,
    highlights,
  }
}
