import type { ReportStatus } from '../../api/types'

export const REPORT_STATUS_META: Record<ReportStatus, { label: string; color: string }> = {
  new: { label: 'Nouveau', color: 'red' },
  in_review: { label: 'En cours', color: 'gold' },
  resolved: { label: 'Résolu', color: 'green' },
  dismissed: { label: 'Classé sans suite', color: 'default' },
}

// Partagée avec le compteur du menu, qui se met à jour quand un statut change.
export const REPORTS_QUERY_KEY = ['conduct-reports']

export const REPORT_STATUSES = Object.keys(REPORT_STATUS_META) as ReportStatus[]