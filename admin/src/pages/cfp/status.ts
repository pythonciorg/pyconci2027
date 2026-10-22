import type { SubmissionFormat, SubmissionStatus } from '../../api/types'

export const STATUS_META: Record<SubmissionStatus, { label: string; color: string }> = {
  soumis: { label: 'Soumis', color: 'blue' },
  en_revue: { label: 'En revue', color: 'gold' },
  accepté: { label: 'Accepté', color: 'green' },
  refusé: { label: 'Refusé', color: 'red' },
}

export const STATUSES = Object.keys(STATUS_META) as SubmissionStatus[]

export const FORMAT_LABELS: Record<SubmissionFormat, string> = {
  talk: 'Talk',
  atelier: 'Atelier',
}
