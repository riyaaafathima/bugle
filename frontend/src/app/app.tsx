import { AppProvider } from '@/app/provider'
import { AnimatedBackground } from '@/components/layout/animated-background'
import { LandingPage } from '@/features/landing/landing-page'

export function App() {
  return (
    <AppProvider>
      <AnimatedBackground />
      <LandingPage />
    </AppProvider>
  )
}