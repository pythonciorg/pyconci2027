import type { ReactNode } from 'react'
import { Navigate, useLocation } from 'react-router-dom'
import { Button, Flex, Result, Spin } from 'antd'

import type { Role } from '../api/types'
import { useAuth } from './AuthContext'

// Redirige vers /login si personne n'est connecté.
export function RequireAuth({ children }: { children: ReactNode }) {
  const { user, loading } = useAuth()
  const location = useLocation()

  if (loading) {
    return (
      <Flex align="center" justify="center" style={{ minHeight: '100vh' }}>
        <Spin size="large" />
      </Flex>
    )
  }
  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname }} />
  return children
}

// Affiche un écran « accès refusé » si le rôle n'est pas dans la liste.
// C'est du confort : la vraie protection est faite par l'API (require_role).
export function RequireRole({ roles, children }: { roles: Role[]; children: ReactNode }) {
  const { user } = useAuth()
  if (!user || !roles.includes(user.role)) {
    return (
      <Result
        status="403"
        title="Accès refusé"
        subTitle="Votre rôle ne permet pas d'accéder à cette page."
        extra={<Button href="/">Retour à l'accueil</Button>}
      />
    )
  }
  return children
}
