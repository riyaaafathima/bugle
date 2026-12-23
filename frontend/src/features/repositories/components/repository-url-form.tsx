import { ArrowRight } from 'lucide-react'
import { type FormEvent, useState } from 'react'

import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { cn } from '@/lib/utils'

type RepositoryUrlFormProps = {
  className?: string
  id?: string
}

export function RepositoryUrlForm({ className, id }: RepositoryUrlFormProps) {
  const [value, setValue] = useState('')

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    // Repository analysis API wiring lands in a follow-up; avoid simulated responses.
  }

  return (
    <form
      id={id}
      onSubmit={handleSubmit}
      className={cn(
        'flex flex-col gap-3 rounded-xl border border-border/60 bg-card/40 p-2 backdrop-blur-md sm:flex-row sm:items-center',
        className,
      )}
    >
      <Input
        value={value}
        onChange={(event) => setValue(event.target.value)}
        placeholder="https://github.com/org/repository"
        aria-label="Repository URL"
        className="h-11 flex-1 border-0 bg-transparent px-3 text-base shadow-none focus-visible:ring-0 dark:bg-transparent"
        autoComplete="off"
        inputMode="url"
      />
      <Button type="submit" className="h-11 shrink-0 gap-2 px-5 sm:min-w-[11rem]">
        Analyze repository
        <ArrowRight className="size-4" aria-hidden />
      </Button>
    </form>
  )
}