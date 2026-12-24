import { AnimatedBackground } from '@/components/layout/animated-background'
import { Footer } from '@/features/landing/components/footer'
import { Navbar } from '@/features/landing/components/navbar'
import { CtaSection } from '@/features/landing/sections/cta-section'
import { DocsSection } from '@/features/landing/sections/docs-section'
import { FeaturesSection } from '@/features/landing/sections/features-section'
import { HeroSection } from '@/features/landing/sections/hero-section'
import { WorkflowSection } from '@/features/landing/sections/workflow-section'

export function LandingPage() {
  return (
    <>
      <AnimatedBackground />
      <Navbar />
      <main>
        <HeroSection />
        <WorkflowSection />
        <FeaturesSection />
        <DocsSection />
        <CtaSection />
      </main>
      <Footer />
    </>
  )
}