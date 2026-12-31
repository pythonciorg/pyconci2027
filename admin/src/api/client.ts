import { API_URL } from '../config'
import { tokenStore } from '../auth/tokenStore'
import type { Tokens } from './types'

export class ApiError extends Error {
  status: number
  retryAfter: number | null

  constructor(status: number, message: string, retryAfter: number | null = null) {
    super(message)
    this.status = status
    this.retryAfter = retryAfter
  }
}

type RequestOptions = {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'
  body?: unknown
  // false pour les routes publiques (login, verify…) : pas de token, pas de rafraîchissement.
  auth?: boolean
  // 'blob' pour un fichier (PDF…) au lieu de JSON.
  responseType?: 'json' | 'blob'
}

let onUnauthorized: () => void = () => {}

// Appelé par AuthProvider : que faire quand la session est définitivement expirée.
export function setUnauthorizedHandler(handler: () => void) {
  onUnauthorized = handler
}

// Un seul rafraîchissement à la fois, même si plusieurs requêtes reçoivent un 401 en même temps.
let refreshing: Promise<boolean> | null = null

function refreshTokens(): Promise<boolean> {
  const refresh = tokenStore.getRefresh()
  if (!refresh) return Promise.resolve(false)

  refreshing ??= fetch(`${API_URL}/auth/refresh`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ token: refresh }),
  })
    .then(async (res) => {
      if (!res.ok) return false
      const tokens = (await res.json()) as Tokens
      tokenStore.setTokens(tokens.access_token, tokens.refresh_token)
      return true
    })
    .catch(() => false)
    .finally(() => {
      refreshing = null
    })
  return refreshing
}

async function errorMessage(res: Response): Promise<string> {
  try {
    const data = await res.json()
    // FastAPI : detail est un texte, ou une liste d'erreurs de validation (422).
    if (typeof data.detail === 'string') return data.detail
    if (Array.isArray(data.detail)) return data.detail.map((e: { msg: string }) => e.msg).join(' · ')
  } catch {
    // corps vide ou non JSON
  }
  return `Erreur ${res.status}`
}

export async function api<T>(path: string, options: RequestOptions = {}, retried = false): Promise<T> {
  const { method = 'GET', body, auth = true } = options
  const headers: Record<string, string> = {}
  // FormData (fichiers) : le navigateur fixe lui-même le Content-Type.
  const isForm = body instanceof FormData
  if (body !== undefined && !isForm) headers['Content-Type'] = 'application/json'
  const access = auth ? tokenStore.getAccess() : null
  if (access) headers.Authorization = `Bearer ${access}`

  let res: Response
  try {
    res = await fetch(`${API_URL}${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : isForm ? body : JSON.stringify(body),
    })
  } catch {
    throw new ApiError(0, "Impossible de joindre l'API. Le serveur est-il démarré ?")
  }

  if (res.status === 401 && auth) {
    // access_token expiré : on tente une fois de le renouveler, puis on rejoue la requête.
    if (!retried && (await refreshTokens())) return api<T>(path, options, true)
    tokenStore.clearTokens()
    onUnauthorized()
    throw new ApiError(401, 'Session expirée, veuillez vous reconnecter')
  }

  if (!res.ok) {
    const retryAfter = res.headers.get('Retry-After')
    throw new ApiError(res.status, await errorMessage(res), retryAfter ? Number(retryAfter) : null)
  }

  if (res.status === 204) return undefined as T
  if (options.responseType === 'blob') return (await res.blob()) as T
  return (await res.json()) as T
}
