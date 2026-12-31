import { useQuery } from '@tanstack/react-query'

import { api } from './api/client'
import type { Topic } from './api/types'

// Valeurs envoyées par le formulaire CFP du site.
const LEVELS: Record<string, string> = { debutant: 'Débutant', intermediaire: 'Intermédiaire', avance: 'Avancé' }
export const LEVEL_OPTIONS = Object.entries(LEVELS).map(([value, label]) => ({ value, label }))
export const levelLabel = (level: string | null) => (level ? (LEVELS[level] ?? level) : '—')

export function useTopics() {
  const query = useQuery({ queryKey: ['topics'], queryFn: () => api<Topic[]>('/topics', { auth: false }) })
  const topics = query.data ?? []
  return {
    topics,
    error: query.error,
    topicOptions: topics.map((t) => ({ value: t.slug, label: t.name })),
    // Une valeur inconnue (ancienne proposition) s'affiche telle quelle.
    topicLabel: (slug: string | null) => topics.find((t) => t.slug === slug)?.name ?? (slug || '—'),
  }
}
