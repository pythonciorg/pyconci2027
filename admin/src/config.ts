export const API_URL = (import.meta.env.VITE_API_URL ?? 'http://127.0.0.1:8000').replace(/\/$/, '')

// Rôles autorisés à entrer dans l'interface d'administration.
export const STAFF_ROLES = ['admin', 'moderator', 'staff'] as const
export type StaffRole = (typeof STAFF_ROLES)[number]
