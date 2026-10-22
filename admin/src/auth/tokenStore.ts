// Stockage des tokens dans le navigateur. Chaque accès est protégé : le stockage
// peut être indisponible (navigation privée, données bloquées).

const ACCESS_KEY = 'pyconci_admin_access'
const REFRESH_KEY = 'pyconci_admin_refresh'
const OTP_TOKEN_KEY = 'pyconci_admin_otp_token'
const OTP_EMAIL_KEY = 'pyconci_admin_otp_email'

function read(storage: Storage, key: string): string | null {
  try {
    return storage.getItem(key)
  } catch {
    return null
  }
}

function write(storage: Storage, key: string, value: string | null): void {
  try {
    if (value === null) storage.removeItem(key)
    else storage.setItem(key, value)
  } catch {
    // stockage indisponible : la session ne survivra pas à un rechargement, sans plus
  }
}

export const tokenStore = {
  getAccess: () => read(localStorage, ACCESS_KEY),
  getRefresh: () => read(localStorage, REFRESH_KEY),
  setTokens(access: string, refresh: string) {
    write(localStorage, ACCESS_KEY, access)
    write(localStorage, REFRESH_KEY, refresh)
  },
  clearTokens() {
    write(localStorage, ACCESS_KEY, null)
    write(localStorage, REFRESH_KEY, null)
  },

  // Étape « code » de la connexion : gardée en sessionStorage pour survivre
  // à un rechargement de la page, et oubliée à la fermeture de l'onglet.
  getOtp: () => ({ token: read(sessionStorage, OTP_TOKEN_KEY), email: read(sessionStorage, OTP_EMAIL_KEY) }),
  setOtp(token: string, email?: string) {
    write(sessionStorage, OTP_TOKEN_KEY, token)
    if (email !== undefined) write(sessionStorage, OTP_EMAIL_KEY, email)
  },
  clearOtp() {
    write(sessionStorage, OTP_TOKEN_KEY, null)
    write(sessionStorage, OTP_EMAIL_KEY, null)
  },
}
