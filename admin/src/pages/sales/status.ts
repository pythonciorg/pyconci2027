import type { OrderStatus, TicketStatus } from '../../api/types'

export const ORDER_STATUS_META: Record<OrderStatus, { label: string; color: string }> = {
  en_attente: { label: 'En attente', color: 'gold' },
  payé: { label: 'Payée', color: 'green' },
  échoué: { label: 'Échouée', color: 'red' },
  annulé: { label: 'Annulée', color: 'default' },
}

export const TICKET_STATUS_META: Record<TicketStatus, { label: string; color: string }> = {
  valide: { label: 'Valide', color: 'green' },
  utilisé: { label: 'Utilisé', color: 'blue' },
  annulé: { label: 'Annulé', color: 'default' },
}

export const ORDER_STATUSES = Object.keys(ORDER_STATUS_META) as OrderStatus[]
export const TICKET_STATUSES = Object.keys(TICKET_STATUS_META) as TicketStatus[]
