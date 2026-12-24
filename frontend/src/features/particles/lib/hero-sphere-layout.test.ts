import { describe, expect, it } from 'vitest'

import { heroSphereLayout } from '@/features/particles/lib/hero-sphere-layout'

const CAMERA = { fovDegrees: 42, distance: 4.05 }
const HALF_HEIGHT = 4.05 * Math.tan((42 * Math.PI) / 360)
const OUTER_RADIUS = 1.2

describe('heroSphereLayout', () => {
  it('places the sphere in the right column on desktop', () => {
    const layout = heroSphereLayout(1440, 900, CAMERA)
    const halfWidth = HALF_HEIGHT * (1440 / 900)

    expect(layout.offsetX).toBeGreaterThan(0.5)
    expect(layout.offsetX + layout.scale * OUTER_RADIUS).toBeLessThanOrEqual(halfWidth)
    expect(layout.offsetX - layout.scale * OUTER_RADIUS).toBeGreaterThan(-0.15)
  })

  it('stacks a smaller sphere below the copy on mobile', () => {
    const layout = heroSphereLayout(390, 844, CAMERA)
    const halfWidth = HALF_HEIGHT * (390 / 844)

    expect(layout.offsetX).toBe(0)
    expect(layout.offsetY).toBeLessThan(0)
    expect(layout.scale).toBeLessThan(1)
    expect(layout.scale * OUTER_RADIUS).toBeLessThanOrEqual(halfWidth)
    expect(layout.offsetY - layout.scale * OUTER_RADIUS).toBeGreaterThanOrEqual(
      -HALF_HEIGHT,
    )
  })

  it('follows an explicit side-by-side decision from the CSS breakpoint', () => {
    const layout = heroSphereLayout(1009, 768, CAMERA, true)

    expect(layout.offsetX).toBeGreaterThan(0.5)
  })

  it('stacks on portrait tablets instead of overlapping the copy', () => {
    const layout = heroSphereLayout(820, 1180, CAMERA)

    expect(layout.offsetX).toBe(0)
    expect(layout.offsetY + layout.scale * OUTER_RADIUS).toBeLessThan(0)
  })
})
