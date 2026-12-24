import { Link } from 'react-router'

export function NotFoundPage() {
  return (
    <div className="flex min-h-dvh flex-col items-start justify-center bg-[#000B09] px-6 text-[#E8F5F1] sm:px-10">
      <p className="text-[0.7rem] font-medium tracking-[0.18em] text-[#00D9A5]/80 uppercase">
        404
      </p>
      <h1 className="mt-3 text-3xl font-semibold tracking-tight">Page not found</h1>
      <p className="mt-3 max-w-md text-sm leading-relaxed text-[#E8F5F1]/65">
        That route is not part of the Bugle workspace. Return to the landing page to register a
        repository.
      </p>
      <Link
        to="/"
        className="mt-6 inline-flex h-11 items-center rounded-full bg-[#00D9A5] px-5 text-sm font-medium text-[#000B09] focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-[#00D9A5]"
      >
        Back to landing
      </Link>
    </div>
  )
}
