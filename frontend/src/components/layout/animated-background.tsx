import type { CSSProperties } from 'react'

const STRAND_OFFSETS = [-4, -3, -2, -1, 0, 1, 2, 3, 4]

function ribbonPath(o: number): string {
  return [
    `M 1760 ${-60 + o * 22}`,
    `C ${1300 + o * 10} ${140 + o * 18}, ${780 + o * 6} ${330 + o * 10}, ${640 + o * 3} ${560 + o * 4}`,
    `C ${560 - o * 2} ${680 + o * 3}, ${900 + o * 8} ${650 + o * 12}, ${1250 + o * 10} ${770 + o * 16}`,
    `C ${1450 + o * 10} ${840 + o * 18}, 1620 ${980 + o * 20}, 1760 ${1100 + o * 22}`,
  ].join(' ')
}

function tailPath(o: number): string {
  return `M -40 ${900 + o * 14} C 200 ${840 + o * 10}, 420 ${700 + o * 6}, 640 ${590 + o * 2}`
}

const baseWashStyle: CSSProperties = {
  background: `
    radial-gradient(ellipse 55% 45% at 12% 18%, oklch(0.22 0.06 155 / 0.55), transparent 70%),
    radial-gradient(ellipse 40% 35% at 88% 72%, oklch(0.18 0.05 175 / 0.4), transparent 65%),
    linear-gradient(165deg, oklch(0.08 0.02 155) 0%, oklch(0.11 0.025 150) 45%, oklch(0.07 0.018 160) 100%)
  `,
}

const starfieldStyle: CSSProperties = {
  backgroundImage:
    'radial-gradient(circle, oklch(0.95 0.12 128 / 0.45) 1px, transparent 1.6px), radial-gradient(circle, oklch(0.85 0.08 180 / 0.35) 0.8px, transparent 1.4px)',
  backgroundSize: '120px 120px, 200px 200px',
  backgroundPosition: '0 0, 60px 40px',
  maskImage: 'radial-gradient(ellipse 90% 80% at 50% 40%, black, transparent)',
}

const dotGridStyle: CSSProperties = {
  backgroundImage:
    'radial-gradient(circle, oklch(0.9 0.22 128 / 0.22) 1px, transparent 1.6px)',
  backgroundSize: '56px 56px',
  maskImage: 'radial-gradient(ellipse 42% 38% at 16% 22%, black, transparent)',
}

const vignetteStyle: CSSProperties = {
  background:
    'radial-gradient(ellipse 78% 68% at 50% 48%, transparent 42%, oklch(0.06 0.015 155 / 0.92) 100%)',
}

export function AnimatedBackground() {
  return (
    <div
      aria-hidden
      className="pointer-events-none fixed inset-0 -z-10 overflow-hidden bg-background"
    >
      <div className="absolute inset-0" style={baseWashStyle} />
      <div className="bugle-starfield absolute inset-0 opacity-70" style={starfieldStyle} />
      <div className="absolute inset-0 opacity-80" style={dotGridStyle} />

      <svg
        className="bugle-ribbon-layer absolute inset-0 size-full"
        viewBox="0 0 1600 1000"
        preserveAspectRatio="xMidYMid slice"
        fill="none"
      >
        <defs>
          <linearGradient id="bg-ribbon" gradientUnits="userSpaceOnUse" x1="600" y1="0" x2="1600" y2="0">
            <stop offset="0" stopColor="#e2ff6b">
              <animate
                attributeName="stop-color"
                dur="18s"
                repeatCount="indefinite"
                values="#e2ff6b;#c8ff4d;#a3ff12;#c8ff4d;#e2ff6b"
              />
            </stop>
            <stop offset="0.35" stopColor="#a3ff12" />
            <stop offset="0.7" stopColor="#34d399" />
            <stop offset="1" stopColor="#2dd4bf" />
          </linearGradient>
          <linearGradient id="bg-tail" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="640" y2="0">
            <stop offset="0" stopColor="#a3ff12" stopOpacity="0" />
            <stop offset="1" stopColor="#c8ff4d" />
          </linearGradient>
          <radialGradient id="bg-core">
            <stop offset="0" stopColor="#f4ffd6" stopOpacity="0.9" />
            <stop offset="0.4" stopColor="#a3ff12" stopOpacity="0.35" />
            <stop offset="1" stopColor="#a3ff12" stopOpacity="0" />
          </radialGradient>
          <filter id="bg-glow" x="-20%" y="-20%" width="140%" height="140%">
            <feGaussianBlur stdDeviation="14" />
          </filter>
        </defs>

        <g className="bugle-ribbon-glow" filter="url(#bg-glow)" opacity="0.48">
          {STRAND_OFFSETS.map((o) => (
            <path key={`glow-r-${o}`} d={ribbonPath(o)} stroke="url(#bg-ribbon)" strokeWidth="6" />
          ))}
          {STRAND_OFFSETS.map((o) => (
            <path key={`glow-t-${o}`} d={tailPath(o)} stroke="url(#bg-tail)" strokeWidth="5" />
          ))}
        </g>

        <g className="bugle-ribbon-strands">
          {STRAND_OFFSETS.map((o) => (
            <path
              key={`r-${o}`}
              d={ribbonPath(o)}
              stroke="url(#bg-ribbon)"
              strokeWidth={o === 0 ? 2.2 : 1.2}
              strokeOpacity={1 - Math.abs(o) * 0.18}
            />
          ))}
          {STRAND_OFFSETS.map((o) => (
            <path
              key={`t-${o}`}
              d={tailPath(o)}
              stroke="url(#bg-tail)"
              strokeWidth="1"
              strokeOpacity={1 - Math.abs(o) * 0.2}
            />
          ))}
        </g>

        <g className="bugle-ribbon-core">
          <circle cx="640" cy="570" r="140" fill="url(#bg-core)" />
          <circle cx="640" cy="570" r="52" fill="url(#bg-core)" opacity="0.65" />
        </g>
      </svg>

      <div className="absolute inset-0" style={vignetteStyle} />
    </div>
  )
}

/** @deprecated Use {@link AnimatedBackground} */
export const AppBackground = AnimatedBackground