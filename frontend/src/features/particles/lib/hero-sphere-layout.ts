const SPHERE_OUTER_RADIUS = 1.2
const SIDE_LAYOUT_MIN_WIDTH = 1024
const SIDE_LAYOUT_MIN_ASPECT = 1.15
const COMPACT_STACKED_MAX_HEIGHT = 720

/** Mirrors the side-by-side media query in global.css. */
export const HERO_SIDE_LAYOUT_QUERY = '(min-width: 1024px) and (min-aspect-ratio: 23 / 20)'

/** Prefer the CSS media query so a scrollbar-narrowed canvas can't disagree with the copy layout. */
export function matchesHeroSideLayout(width: number, height: number): boolean {
  if (typeof window !== 'undefined' && typeof window.matchMedia === 'function') {
    return window.matchMedia(HERO_SIDE_LAYOUT_QUERY).matches
  }
  return width >= SIDE_LAYOUT_MIN_WIDTH && width / Math.max(1, height) >= SIDE_LAYOUT_MIN_ASPECT
}

export type HeroSphereLayout = {
  offsetX: number
  offsetY: number
  scale: number
}

export type HeroCamera = {
  fovDegrees: number
  distance: number
}

/**
 * Places the formed sphere, in world units, for the hero composition: a right
 * column on wide viewports and below the copy on tablet and mobile. The vortex
 * and scan formations are unaffected.
 */
export function heroSphereLayout(
  width: number,
  height: number,
  camera: HeroCamera,
  sideBySide = width >= SIDE_LAYOUT_MIN_WIDTH && width / Math.max(1, height) >= SIDE_LAYOUT_MIN_ASPECT,
): HeroSphereLayout {
  const aspect = Math.max(1, width) / Math.max(1, height)
  const halfHeight = camera.distance * Math.tan((camera.fovDegrees * Math.PI) / 360)
  const halfWidth = halfHeight * aspect

  if (sideBySide) {
    const scale = Math.min(
      1,
      halfWidth * 0.4,
      (halfHeight * 0.78) / SPHERE_OUTER_RADIUS,
    )
    const offsetX = halfWidth - scale * SPHERE_OUTER_RADIUS * 1.08 - halfWidth * 0.04
    return { offsetX, offsetY: -halfHeight * 0.02, scale }
  }

  // Short phones don't leave room below the copy, so the sphere rises from the bottom edge instead.
  const compact = height < COMPACT_STACKED_MAX_HEIGHT
  const scale = Math.min(
    0.72,
    (halfWidth * 0.78) / SPHERE_OUTER_RADIUS,
    (halfHeight * (compact ? 0.3 : 0.36)) / SPHERE_OUTER_RADIUS,
  )
  const radius = scale * SPHERE_OUTER_RADIUS
  const offsetY = compact
    ? -halfHeight + radius * 0.2
    : -(halfHeight - radius - halfHeight * 0.06)
  return { offsetX: 0, offsetY, scale }
}
