import { createContext, useContext } from 'react'

import type { OTPChallenge, User } from '../api/types'

export interface AuthContextValue {
  user: User | null
  // true pendant la vérification de la session au chargement de la page.
  loading: boolean
  // Étape 1 : email + mot de passe → un code est envoyé par email.
  login: (email: string, password: string) => Promise<OTPChallenge>
  // Étape 2 : le code reçu → l'utilisateur est connecté.
  verifyCode: (code: string) => Promise<void>
  resendCode: () => Promise<OTPChallenge>
  cancelCode: () => void
  logout: () => void
}

export const AuthContext = createContext<AuthContextValue | null>(null)

export function useAuth(): AuthContextValue {
  const value = useContext(AuthContext)
  if (!value) throw new Error('useAuth doit être utilisé dans <AuthProvider>')
  return value
}
