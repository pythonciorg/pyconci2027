import { Navigate, Route, Routes, useSearchParams } from 'react-router-dom'
import { Button, Result } from 'antd'

import { useAuth } from './auth/AuthContext'
import { RequireAuth, RequireRole } from './auth/guards'
import AdminLayout from './layout/AdminLayout'
import { homePathFor } from './layout/navigation'
import DashboardPage from './pages/DashboardPage'
import LoginPage from './pages/LoginPage'
import CfpPage from './pages/cfp/CfpPage'
import CategoriesPage from './pages/sales/CategoriesPage'
import OrdersPage from './pages/sales/OrdersPage'
import ScanPage from './pages/sales/ScanPage'
import TicketsPage from './pages/sales/TicketsPage'
import UsersPage from './pages/users/UsersPage'
import ReportsPage from './pages/reports/ReportsPage'
import LettersPage from './pages/letters/LettersPage'
import ProgramPage from './pages/program/ProgramPage'
import PromoCodesPage from './pages/sales/PromoCodesPage'
import SpeakersPage from './pages/speakers/SpeakersPage'

// Page d'accueil : le premier module autorisé pour le rôle (tableau de bord pour un admin, CFP sinon).
function Home() {
  const { user } = useAuth()
  return <Navigate to={user ? homePathFor(user.role) : '/login'} replace />
}

// Recréé à chaque recherche (?q=…) lancée depuis la barre du haut, même si l'écran est déjà ouvert.
function TicketsRoute() {
  const [searchParams] = useSearchParams()
  return <TicketsPage key={searchParams.get('q') ?? ''} />
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route
        element={
          <RequireAuth>
            <AdminLayout />
          </RequireAuth>
        }
      >
        <Route index element={<Home />} />
        <Route
          path="dashboard"
          element={
            <RequireRole roles={['admin']}>
              <DashboardPage />
            </RequireRole>
          }
        />
        <Route
          path="cfp"
          element={
            <RequireRole roles={['admin', 'moderator', 'staff']}>
              <CfpPage />
            </RequireRole>
          }
        />
        <Route
          path="speakers"
          element={
            <RequireRole roles={['admin', 'staff']}>
              <SpeakersPage />
            </RequireRole>
          }
        />
        <Route
          path="letters"
          element={
            <RequireRole roles={['admin']}>
              <LettersPage />
            </RequireRole>
          }
        />
        <Route
          path="program"
          element={
            <RequireRole roles={['admin', 'staff']}>
              <ProgramPage />
            </RequireRole>
          }
        />
        <Route
          path="promo-codes"
          element={
            <RequireRole roles={['admin']}>
              <PromoCodesPage />
            </RequireRole>
          }
        />
        <Route
          path="categories"
          element={
            <RequireRole roles={['admin']}>
              <CategoriesPage />
            </RequireRole>
          }
        />
        <Route
          path="orders"
          element={
            <RequireRole roles={['admin']}>
              <OrdersPage />
            </RequireRole>
          }
        />
        <Route
          path="scan"
          element={
            <RequireRole roles={['admin', 'staff']}>
              <ScanPage />
            </RequireRole>
          }
        />
        <Route
          path="tickets"
          element={
            <RequireRole roles={['admin', 'staff']}>
              <TicketsRoute />
            </RequireRole>
          }
        />
        <Route
          path="reports"
          element={
            <RequireRole roles={['admin']}>
              <ReportsPage />
            </RequireRole>
          }
        />
        <Route
          path="users"
          element={
            <RequireRole roles={['admin']}>
              <UsersPage />
            </RequireRole>
          }
        />
        <Route
          path="*"
          element={<Result status="404" title="Page introuvable" extra={<Button href="/">Retour à l'accueil</Button>} />}
        />
      </Route>
    </Routes>
  )
}
