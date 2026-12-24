import { ArrowRight } from 'lucide-react'

export function HeroCopy() {
  return (
    <div className="bugle-hero-column">
      <p className="text-[0.7rem] font-medium tracking-[0.22em] text-[#00D9A5]/85 uppercase sm:text-xs">
        AI code intelligence
      </p>

      <h1 className="bugle-hero-headline mt-5 font-semibold text-[#E8F5F1] sm:mt-6">
        <span className="block sm:whitespace-nowrap">Trace every bug</span>{' '}
        <span className="block sm:whitespace-nowrap">
          to its{' '}
          <em className="font-display pr-[0.04em] font-normal text-[#00D9A5] italic">
            source
          </em>
          .
        </span>
      </h1>

      <p className="mt-5 max-w-[26rem] text-pretty text-[0.95rem] leading-relaxed text-[#E8F5F1]/62 sm:mt-7 sm:text-lg">
        Bugle maps your repository&rsquo;s structure and dependencies, then investigates
        likely defects with AI&mdash;grounded in the code that actually runs.
      </p>

      <div className="mt-7 flex flex-wrap items-center gap-x-5 gap-y-4 sm:gap-x-6 sm:mt-10">
        <a
          href="#analyze"
          className="group inline-flex h-12 items-center gap-2.5 rounded-full bg-[#00D9A5] pr-5 pl-6 text-sm font-medium text-[#000B09] shadow-[0_0_32px_rgba(0,217,165,0.28)] transition-[box-shadow,background-color] hover:bg-[#1BE3B2] hover:shadow-[0_0_44px_rgba(0,217,165,0.42)] focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-[#00D9A5]"
        >
          Analyze a repository
          <ArrowRight
            className="size-4 transition-transform group-hover:translate-x-0.5 motion-reduce:transition-none"
            aria-hidden
          />
        </a>
        <a
          href="#how-it-works"
          className="text-sm text-[#E8F5F1]/70 underline decoration-[#16866B] decoration-1 underline-offset-[6px] transition-colors hover:text-[#E8F5F1] hover:decoration-[#00D9A5] focus-visible:rounded-sm focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-[#00D9A5]"
        >
          See how it works
        </a>
      </div>
    </div>
  )
}
