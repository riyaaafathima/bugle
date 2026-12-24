import { type FormEvent, useId, useState } from 'react'

import { useRepositoryRegistration } from '@/features/repositories/context/repository-registration-context'

function resolveFormErrorMessage(status: number | undefined, message: string): string {
  if (status === 409) {
    return message
  }
  if (status === 400 || status === 422) {
    return message
  }
  if (status !== undefined && status >= 500) {
    return 'The server encountered an error. Please try again later.'
  }
  return message
}

export function useRepositoryUrlForm() {
  const feedbackId = useId()
  const [value, setValue] = useState('')
  const [clientError, setClientError] = useState<string | null>(null)
  const {
    registerByUrl,
    isSubmitting,
    submitError,
    submitErrorStatus,
    lastRegistered,
    clearSubmitError,
  } = useRepositoryRegistration()

  const showSuccess = Boolean(lastRegistered) && !submitError && !clientError && !isSubmitting

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (isSubmitting) {
      return
    }

    const trimmed = value.trim()
    if (!trimmed) {
      setClientError('Enter a repository URL to continue.')
      return
    }

    setClientError(null)
    clearSubmitError()
    registerByUrl(trimmed)
  }

  function handleChange(nextValue: string) {
    setValue(nextValue)
    if (clientError) {
      setClientError(null)
    }
    if (submitError) {
      clearSubmitError()
    }
  }

  const displayError = clientError
    ? clientError
    : submitError
      ? resolveFormErrorMessage(submitErrorStatus, submitError)
      : null

  return {
    feedbackId,
    value,
    isSubmitting,
    lastRegistered,
    showSuccess,
    displayError,
    handleSubmit,
    handleChange,
  }
}
