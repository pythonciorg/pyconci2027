import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'
import { useQueryClient } from '@tanstack/react-query'

import { ApiError, api, setUnauthorizedHandler } from '../api/client'
import type { OTPChallenge, Tokens, User } from '../api/types'
import { STAFF_ROLES } from '../config'
import { AuthContext, type AuthContextValue } from './AuthContext'
import { tokenStore } from './tokenStore'

const isStaff = (user: User) => (STAFF_ROLES as readonly string[]).includes(user.role)

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient()
  const [user, setUser] = useState<User | null>(null)
  // Chargement seulement s'il y a une session enregistrée à vérifier.
  const [loading, setLoading] = useState(() => tokenStore.getAccess() !== null)

  const logout = useCallback(() => {
    tokenStore.clearTokens()
    tokenStore.clearOtp()
    queryClient.clear()
    setUser(null)
  }, [queryClient])

  // Récupère le profil ; refuse les comptes qui ne font pas partie de l'organisation.
  const loadUser = useCallback(async () => {
    const me = await api<User>('/auth/me')
    if (!isStaff(me)) {
      logout()
      throw new ApiError(403, "Accès réservé à l'équipe d'organisation (admin, modérateur ou staff)")
    }
    setUser(me)
  }, [logout])

  useEffect(() => {
    setUnauthorizedHandler(() => setUser(null))
    // Au chargement : si des tokens sont enregistrés, on vérifie qu'ils sont encore valides.
    if (!tokenStore.getAccess()) return
    const restoreSession = async () => {
      try {
        await loadUser()
      } catch {
        logout()
      } finally {
        setLoading(false)
      }
    }
    restoreSession()
  }, [loadUser, logout])

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      loading,

      async login(email, password) {
        const challenge = await api<OTPChallenge>('/auth/login', {
          method: 'POST',
          body: { email, password },
          auth: false,
        })
        tokenStore.setOtp(challenge.otp_token, email)
        return challenge
      },

      async verifyCode(code) {
        const { token } = tokenStore.getOtp()
        if (!token) throw new ApiError(400, 'Demande expirée, veuillez vous reconnecter')
        const tokens = await api<Tokens>('/auth/otp/verify', {
          method: 'POST',
          body: { otp_token: token, code },
          auth: false,
        })
        tokenStore.setTokens(tokens.access_token, tokens.refresh_token)
        tokenStore.clearOtp()
        await loadUser()
      },

      async resendCode() {
        const { token } = tokenStore.getOtp()
        if (!token) throw new ApiError(400, 'Demande expirée, veuillez vous reconnecter')
        const challenge = await api<OTPChallenge>('/auth/otp/resend', {
          method: 'POST',
          body: { otp_token: token },
          auth: false,
        })
        // Le serveur renvoie un nouvel otp_token : il remplace l'ancien.
        tokenStore.setOtp(challenge.otp_token)
        return challenge
      },

      cancelCode: () => tokenStore.clearOtp(),
      logout,
    }),
    [user, loading, loadUser, logout],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
