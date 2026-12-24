import { describe, expect, it } from 'vitest'

import {
  DESKTOP_PARTICLE_COUNT,
  MOBILE_PARTICLE_COUNT,
  generateParticlePositions,
  getParticleCount,
} from '@/features/particles/lib/generate-particle-positions'

function maxRadius(positions: Float32Array): number {
  let max = 0
  for (let i = 0; i < positions.length; i += 3) {
    const radius = Math.hypot(positions[i], positions[i + 1], positions[i + 2])
    if (radius > max) {
      max = radius
    }
  }
  return max
}

function maxAbsX(positions: Float32Array): number {
  let max = 0
  for (let i = 0; i < positions.length; i += 3) {
    max = Math.max(max, Math.abs(positions[i]))
  }
  return max
}

describe('generateParticlePositions', () => {
  it('returns stable desktop and mobile counts', () => {
    expect(getParticleCount(1280)).toBe(DESKTOP_PARTICLE_COUNT)
    expect(getParticleCount(390)).toBe(MOBILE_PARTICLE_COUNT)
  })

  it('builds a volumetric sphere with a wider scattered cloud', () => {
    const particles = generateParticlePositions(400, 42)

    expect(particles.spherePositions).toHaveLength(1200)
    expect(particles.scatterPositions).toHaveLength(1200)
    expect(particles.vortexPositions).toHaveLength(1200)
    expect(particles.scanPositions).toHaveLength(1200)
    expect(particles.sizes).toHaveLength(400)
    expect(particles.tones).toHaveLength(400)
    expect(maxRadius(particles.spherePositions)).toBeLessThan(1.4)
    expect(maxRadius(particles.scatterPositions)).toBeGreaterThan(
      maxRadius(particles.spherePositions),
    )
    expect(maxAbsX(particles.vortexPositions)).toBeGreaterThan(1.2)
    expect(maxAbsX(particles.scanPositions)).toBeGreaterThan(1.1)
  })

  it('is deterministic for a given seed', () => {
    const first = generateParticlePositions(32, 7)
    const second = generateParticlePositions(32, 7)
    expect(Array.from(first.spherePositions)).toEqual(
      Array.from(second.spherePositions),
    )
    expect(Array.from(first.vortexPositions)).toEqual(
      Array.from(second.vortexPositions),
    )
    expect(Array.from(first.scanPositions)).toEqual(
      Array.from(second.scanPositions),
    )
  })
})
