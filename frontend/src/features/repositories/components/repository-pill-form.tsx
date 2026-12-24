import { ArrowRight, Loader2 } from 'lucide-react'
import { Link } from 'react-router'

import { useRepositoryUrlForm } from '@/features/repositories/lib/use-repository-url-form'
import { cn } from '@/lib/utils'

type RepositoryPillFormProps = {
  className?: string
  id?: string
}

function GitHubMark({ className }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      className={className}
      aria-hidden
      fill="currentColor"
    >
      <path d="M12 2C6.477 2 2 6.586 2 12.253c0 4.53 2.865 8.37 6.839 9.728.5.094.682-.222.682-.494 0-.244-.009-.89-.014-1.747-2.782.617-3.369-1.37-3.369-1.37-.454-1.178-1.11-1.492-1.11-1.492-.908-.635.069-.622.069-.622 1.004.072 1.532 1.055 1.532 1.055.892 1.565 2.341 1.113 2.91.851.092-.662.35-1.113.636-1.369-2.22-.259-4.555-1.14-4.555-5.073 0-1.12.39-2.036 1.029-2.753-.103-.26-.446-1.302.098-2.714 0 0 .84-.275 2.75 1.05A9.35 9.35 0 0 1 12 6.844a9.35 9.35 0 0 1 2.504.345c1.909-1.325 2.747-1.05 2.747-1.05.546 1.412.203 2.454.1 2.714.64.717 1.028 1.633 1.028 2.753 0 3.943-2.339 4.811-4.566 5.065.359.317.679.943.679 1.902 0 1.373-.012 2.48-.012 2.817 0 .274.18.593.688.492C19.138 20.62 22 16.78 22 12.253 22 6.586 17.523 2 12 2Z" />
    </svg>
  )
}

export function RepositoryPillForm({ className, id }: RepositoryPillFormProps) {
  const {
    feedbackId,
    value,
    isSubmitting,
    lastRegistered,
    showSuccess,
    displayError,
    handleSubmit,
    handleChange,
  } = useRepositoryUrlForm()

  return (
    <div className={cn('w-full max-w-2xl space-y-3', className)}>
      <form
        id={id}
        onSubmit={handleSubmit}
        aria-busy={isSubmitting}
        className="flex items-center gap-2 rounded-full border border-[#16866B]/45 bg-[#000B09]/72 px-3 py-2 shadow-[0_0_40px_rgba(0,217,165,0.08)] backdrop-blur-md focus-within:border-[#00D9A5]/70 focus-within:shadow-[0_0_28px_rgba(0,217,165,0.16)] sm:gap-3 sm:px-4"
      >
        <GitHubMark className="ml-1 size-5 shrink-0 text-[#E8F5F1]/80" />
        <input
          data-testid="repository-url-input"
          value={value}
          onChange={(event) => {
            handleChange(event.target.value)
          }}
          placeholder="Paste GitHub repository URL"
          aria-label="Paste GitHub repository URL"
          aria-invalid={displayError ? true : undefined}
          aria-describedby={displayError || showSuccess ? feedbackId : undefined}
          disabled={isSubmitting}
          autoComplete="off"
          inputMode="url"
          className="h-11 min-w-0 flex-1 bg-transparent text-sm text-[#E8F5F1] outline-none placeholder:text-[#E8F5F1]/45 focus-visible:ring-0 disabled:opacity-70 sm:text-base"
        />
        <button
          type="submit"
          disabled={isSubmitting}
          aria-label={isSubmitting ? 'Registering repository' : 'Analyze repository'}
          className="grid size-11 shrink-0 place-items-center rounded-full bg-[#00D9A5] text-[#000B09] shadow-[0_0_24px_rgba(0,217,165,0.45)] transition-transform hover:scale-[1.03] focus-visible:ring-2 focus-visible:ring-[#00D9A5]/70 focus-visible:outline-none disabled:opacity-70"
        >
          {isSubmitting ? (
            <Loader2 className="size-4 animate-spin" aria-hidden />
          ) : (
            <ArrowRight className="size-4" aria-hidden />
          )}
        </button>
      </form>

      <div
        id={feedbackId}
        role="status"
        aria-live="polite"
        className="min-h-5 px-3 text-center text-sm"
      >
        {displayError ? (
          <p className="text-destructive">{displayError}</p>
        ) : showSuccess && lastRegistered ? (
          <p className="text-[#00D9A5]">
            Registered{' '}
            <span className="font-medium text-[#E8F5F1]">{lastRegistered.name}</span> (
            {lastRegistered.status}) ·{' '}
            <Link
              to={`/repositories/${encodeURIComponent(lastRegistered.id)}`}
              className="underline underline-offset-4 hover:text-[#E8F5F1]"
            >
              Open workspace
            </Link>
          </p>
        ) : null}
      </div>
    </div>
  )
}
