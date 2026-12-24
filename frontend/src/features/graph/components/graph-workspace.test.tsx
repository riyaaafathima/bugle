import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { GraphWorkspace } from '@/features/graph/components/graph-workspace'
import { DEMO_GRAPH_FIXTURE } from '@/features/graph/data/demo-graph-fixture'

describe('GraphWorkspace', () => {
  beforeEach(() => {
    vi.stubGlobal(
      'DOMMatrixReadOnly',
      class {
        m22 = 1
      },
    )
  })

  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  it('renders the demonstration graph and fixture notice', () => {
    render(<GraphWorkspace />)

    expect(screen.getByRole('heading', { name: 'Dependency graph' })).toBeInTheDocument()
    expect(screen.getByText(/Demonstration fixture only/)).toBeInTheDocument()
    expect(screen.getByText('retryWebhook')).toBeInTheDocument()
    expect(screen.getByText('LedgerStore')).toBeInTheDocument()
  })

  it('opens and closes the node inspector', async () => {
    const user = userEvent.setup()
    render(<GraphWorkspace />)

    fireEvent.click(screen.getByText('retryWebhook'))

    expect(screen.getByRole('complementary', { name: 'Node inspector' })).toBeInTheDocument()
    expect(screen.getByText('src/webhooks/handler.ts')).toBeInTheDocument()
    expect(screen.getByText('18–47')).toBeInTheDocument()
    expect(screen.getByText('Incoming relationships')).toBeInTheDocument()
    expect(screen.getByText('Outgoing relationships')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Close inspector' }))
    expect(screen.queryByRole('complementary', { name: 'Node inspector' })).not.toBeInTheDocument()
  })

  it('filters nodes by entity type', async () => {
    const user = userEvent.setup()
    render(<GraphWorkspace />)

    await user.click(screen.getByRole('checkbox', { name: 'Method' }))

    expect(screen.queryByText('write')).not.toBeInTheDocument()
    expect(screen.getByText('retryWebhook')).toBeInTheDocument()
  })

  it('shows an empty state when the dataset has no nodes', () => {
    render(<GraphWorkspace dataset={{ nodes: [], edges: [] }} />)

    expect(screen.getByRole('heading', { name: 'Dependency graph' })).toBeInTheDocument()
    expect(screen.getByText(/No graph nodes are available to display/)).toBeInTheDocument()
  })

  it('shows a filter empty state when every entity type is hidden', async () => {
    const user = userEvent.setup()
    render(<GraphWorkspace dataset={DEMO_GRAPH_FIXTURE} />)

    for (const label of ['File', 'Module', 'Class', 'Function', 'Method']) {
      await user.click(screen.getByRole('checkbox', { name: label }))
    }

    expect(screen.getByText(/No nodes match the current type filters/)).toBeInTheDocument()
  })
})
