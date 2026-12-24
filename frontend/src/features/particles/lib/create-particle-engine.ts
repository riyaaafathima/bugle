import * as THREE from 'three'

import {
  generateParticlePositions,
  getParticleCount,
} from '@/features/particles/lib/generate-particle-positions'
import {
  heroSphereLayout,
  matchesHeroSideLayout,
} from '@/features/particles/lib/hero-sphere-layout'
import fragmentShader from '@/features/particles/shaders/particle.frag.glsl?raw'
import vertexShader from '@/features/particles/shaders/particle.vert.glsl?raw'

const MAX_PIXEL_RATIO = 1.75
const REVEAL_START_S = 0.55
const REVEAL_END_S = 2.15
const FORM_START_S = 2.05
const FORM_END_S = 5.15
const MAIN_GLOW = new THREE.Vector3(0.0, 0.851, 0.647)
const SECONDARY = new THREE.Vector3(0.086, 0.525, 0.42)
const DARK_TEAL = new THREE.Vector3(0.027, 0.329, 0.251)

export type ParticleEngine = {
  dispose: () => void
  setScanActive: (active: boolean) => void
}

export type ParticleEngineOptions = {
  getScrollRoot?: () => HTMLElement | null
}

function prefersReducedMotion(): boolean {
  return window.matchMedia('(prefers-reduced-motion: reduce)').matches
}

function canCreateWebGL(): boolean {
  try {
    const probe = document.createElement('canvas')
    const gl =
      probe.getContext('webgl2', { failIfMajorPerformanceCaveat: false }) ??
      probe.getContext('webgl', { failIfMajorPerformanceCaveat: false })
    return Boolean(gl)
  } catch {
    return false
  }
}

function clamp01(value: number): number {
  return Math.min(1, Math.max(0, value))
}

function smoothstep(edge0: number, edge1: number, value: number): number {
  const t = clamp01((value - edge0) / Math.max(0.0001, edge1 - edge0))
  return t * t * (3 - 2 * t)
}

function readMorphTarget(scrollRoot: HTMLElement | null): number {
  if (!scrollRoot) {
    return 0
  }
  const rect = scrollRoot.getBoundingClientRect()
  const range = Math.max(1, scrollRoot.offsetHeight - window.innerHeight)
  return clamp01(-rect.top / range)
}

export function createParticleEngine(
  canvas: HTMLCanvasElement,
  container: HTMLElement,
  options: ParticleEngineOptions = {},
): ParticleEngine | null {
  if (!canCreateWebGL()) {
    return null
  }

  let renderer: THREE.WebGLRenderer
  try {
    renderer = new THREE.WebGLRenderer({
      canvas,
      antialias: false,
      alpha: true,
      powerPreference: 'high-performance',
    })
  } catch {
    return null
  }

  if (!renderer.getContext()) {
    renderer.dispose()
    return null
  }

  renderer.setClearColor(0x000b09, 1)
  renderer.outputColorSpace = THREE.SRGBColorSpace
  renderer.toneMapping = THREE.NoToneMapping

  const scene = new THREE.Scene()
  const camera = new THREE.PerspectiveCamera(42, 1, 0.1, 24)
  camera.position.set(0, 0, 4.05)

  const particleCount = getParticleCount(window.innerWidth)
  const attributes = generateParticlePositions(particleCount)

  const geometry = new THREE.BufferGeometry()
  geometry.setAttribute(
    'position',
    new THREE.BufferAttribute(attributes.spherePositions, 3),
  )
  geometry.setAttribute(
    'aScatter',
    new THREE.BufferAttribute(attributes.scatterPositions, 3),
  )
  geometry.setAttribute(
    'aVortex',
    new THREE.BufferAttribute(attributes.vortexPositions, 3),
  )
  geometry.setAttribute(
    'aScan',
    new THREE.BufferAttribute(attributes.scanPositions, 3),
  )
  geometry.setAttribute('aSize', new THREE.BufferAttribute(attributes.sizes, 1))
  geometry.setAttribute(
    'aBright',
    new THREE.BufferAttribute(attributes.brightness, 1),
  )
  geometry.setAttribute('aSeed', new THREE.BufferAttribute(attributes.seeds, 1))
  geometry.setAttribute('aTone', new THREE.BufferAttribute(attributes.tones, 1))
  geometry.setAttribute(
    'aHighlight',
    new THREE.BufferAttribute(attributes.highlights, 1),
  )

  const reduceMotion = prefersReducedMotion()
  const uniforms = {
    uTime: { value: 0 },
    uReveal: { value: reduceMotion ? 1 : 0 },
    uProgress: { value: reduceMotion ? 1 : 0 },
    uMorph: { value: 0 },
    uScan: { value: 0 },
    uMouse: { value: new THREE.Vector2(0, 0) },
    uPixelRatio: { value: 1 },
    uMotion: { value: reduceMotion ? 0 : 1 },
    uOffset: { value: new THREE.Vector2(0, 0) },
    uSphereScale: { value: 1 },
    uColorA: { value: MAIN_GLOW.clone() },
    uColorB: { value: SECONDARY.clone() },
    uColorC: { value: DARK_TEAL.clone() },
  }

  const material = new THREE.ShaderMaterial({
    uniforms,
    vertexShader,
    fragmentShader,
    transparent: true,
    depthWrite: false,
    depthTest: false,
    blending: THREE.AdditiveBlending,
    toneMapped: false,
  })

  const points = new THREE.Points(geometry, material)
  scene.add(points)

  const timer = new THREE.Timer()
  timer.connect(document)
  const mouseTarget = new THREE.Vector2(0, 0)
  const mouseCurrent = uniforms.uMouse.value
  let frameId = 0
  let running = false
  let disposed = false
  let introElapsed = reduceMotion ? FORM_END_S : 0
  let morphCurrent = 0
  let scanTarget = 0
  let scanCurrent = 0

  const syncStageVars = (scrollRoot: HTMLElement | null) => {
    if (!scrollRoot) {
      return
    }
    scrollRoot.style.setProperty('--particle-reveal', uniforms.uReveal.value.toFixed(3))
    scrollRoot.style.setProperty('--particle-morph', morphCurrent.toFixed(3))
    scrollRoot.style.setProperty('--particle-scan', scanCurrent.toFixed(3))
    const form = scrollRoot.querySelector('.bugle-hero-form')
    const scanning = scanCurrent > 0.28
    if (scanning) {
      scrollRoot.dataset.scan = 'true'
    } else {
      delete scrollRoot.dataset.scan
    }
    if (morphCurrent > 0.42) {
      scrollRoot.dataset.vortex = 'true'
    } else {
      delete scrollRoot.dataset.vortex
    }
    if (scanning || morphCurrent <= 0.42) {
      form?.setAttribute('inert', '')
      form?.setAttribute('aria-hidden', 'true')
    } else {
      form?.removeAttribute('inert')
      form?.removeAttribute('aria-hidden')
    }
  }

  const resize = () => {
    const width = Math.max(1, container.clientWidth)
    const height = Math.max(1, container.clientHeight)
    const pixelRatio = Math.min(window.devicePixelRatio || 1, MAX_PIXEL_RATIO)

    camera.aspect = width / height
    camera.updateProjectionMatrix()
    renderer.setPixelRatio(pixelRatio)
    renderer.setSize(width, height, false)
    uniforms.uPixelRatio.value = pixelRatio
    const layout = heroSphereLayout(
      width,
      height,
      { fovDegrees: camera.fov, distance: camera.position.z },
      matchesHeroSideLayout(width, height),
    )
    uniforms.uOffset.value.set(layout.offsetX, layout.offsetY)
    uniforms.uSphereScale.value = layout.scale
  }

  const renderFrame = () => {
    if (disposed) {
      return
    }

    timer.update()
    const delta = timer.getDelta()
    const scrollRoot = options.getScrollRoot?.() ?? null
    const morphTarget = scanTarget > 0.5 ? Math.max(readMorphTarget(scrollRoot), 0.92) : readMorphTarget(scrollRoot)

    if (uniforms.uMotion.value > 0) {
      uniforms.uTime.value += delta
      introElapsed += delta
      uniforms.uReveal.value = smoothstep(REVEAL_START_S, REVEAL_END_S, introElapsed)
      uniforms.uProgress.value = smoothstep(FORM_START_S, FORM_END_S, introElapsed)
      mouseCurrent.lerp(mouseTarget, 1 - Math.exp(-delta * 3.2))
      morphCurrent += (morphTarget - morphCurrent) * (1 - Math.exp(-delta * 4.4))
      scanCurrent += (scanTarget - scanCurrent) * (1 - Math.exp(-delta * 3.6))
    } else {
      morphCurrent = morphTarget
      scanCurrent = scanTarget
    }

    uniforms.uMorph.value = morphCurrent
    uniforms.uScan.value = scanCurrent
    syncStageVars(scrollRoot)
    renderer.render(scene, camera)
  }

  const loop = () => {
    if (!running || disposed) {
      return
    }
    renderFrame()
    frameId = window.requestAnimationFrame(loop)
  }

  const start = () => {
    if (running || disposed || document.visibilityState === 'hidden') {
      return
    }
    running = true
    timer.reset()
    frameId = window.requestAnimationFrame(loop)
  }

  const stop = () => {
    running = false
    if (frameId) {
      window.cancelAnimationFrame(frameId)
      frameId = 0
    }
  }

  const onPointerMove = (event: PointerEvent) => {
    if (uniforms.uMotion.value === 0) {
      return
    }
    const rect = container.getBoundingClientRect()
    if (rect.width === 0 || rect.height === 0) {
      return
    }
    mouseTarget.set(
      ((event.clientX - rect.left) / rect.width) * 2 - 1,
      -(((event.clientY - rect.top) / rect.height) * 2 - 1),
    )
  }

  const onPointerLeave = () => {
    mouseTarget.set(0, 0)
  }

  const onVisibilityChange = () => {
    if (document.visibilityState === 'hidden') {
      stop()
      return
    }
    start()
  }

  const motionQuery = window.matchMedia('(prefers-reduced-motion: reduce)')
  const onMotionChange = () => {
    const reduce = motionQuery.matches
    uniforms.uMotion.value = reduce ? 0 : 1
    if (reduce) {
      uniforms.uReveal.value = 1
      uniforms.uProgress.value = 1
      uniforms.uTime.value = 0
      introElapsed = FORM_END_S
      mouseCurrent.set(0, 0)
      mouseTarget.set(0, 0)
    }
    renderFrame()
  }

  const resizeObserver = new ResizeObserver(() => {
    resize()
    if (!running) {
      renderFrame()
    }
  })

  resize()
  renderFrame()
  resizeObserver.observe(container)
  window.addEventListener('pointermove', onPointerMove, { passive: true })
  window.addEventListener('pointerleave', onPointerLeave)
  document.addEventListener('visibilitychange', onVisibilityChange)
  motionQuery.addEventListener('change', onMotionChange)
  start()

  const setScanActive = (active: boolean) => {
    scanTarget = active ? 1 : 0
    if (prefersReducedMotion()) {
      scanCurrent = scanTarget
      uniforms.uScan.value = scanTarget
      renderFrame()
    }
  }

  return {
    setScanActive,
    dispose: () => {
      if (disposed) {
        return
      }
      disposed = true
      stop()
      resizeObserver.disconnect()
      window.removeEventListener('pointermove', onPointerMove)
      window.removeEventListener('pointerleave', onPointerLeave)
      document.removeEventListener('visibilitychange', onVisibilityChange)
      motionQuery.removeEventListener('change', onMotionChange)
      scene.remove(points)
      geometry.dispose()
      material.dispose()
      timer.dispose()
      renderer.dispose()
    },
  }
}
