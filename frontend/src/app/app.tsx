import { BrowserRouter } from 'react-router'

import { AppProvider } from '@/app/provider'
import { AppRoutes } from '@/app/routes'
import { RepositoryRegistrationProvider } from '@/features/repositories/context/repository-registration-context'

export function App() {
  return (
    <AppProvider>
      <BrowserRouter>
        <RepositoryRegistrationProvider>
          <AppRoutes />
        </RepositoryRegistrationProvider>
      </BrowserRouter>
    </AppProvider>
  )
}
