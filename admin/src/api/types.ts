// Types des réponses de l'API, recopiés des schémas Pydantic du backend (app/schemas).

export type Role = 'admin' | 'moderator' | 'staff' | 'participant'

export interface User {
  id: number
  email: string
  full_name: string | null
  role: Role
  is_active: boolean
  created_at: string
}

export interface OTPChallenge {
  message: string
  otp_token: string
}

export interface Tokens {
  access_token: string
  refresh_token: string
  token_type: string
}

export type SubmissionStatus = 'soumis' | 'en_revue' | 'accepté' | 'refusé'
export type SubmissionFormat = 'talk' | 'atelier'

export interface CFPSubmission {
  id: number
  speaker_id: number
  title: string
  description: string
  topic: string
  level: string
  format: SubmissionFormat
  status: SubmissionStatus
  created_at: string
  // Vue reviewers uniquement (null pour le speaker lui-même).
  speaker: { id: number; full_name: string | null; email: string } | null
  review_comment: string | null
}

export interface CategoryStat {
  category_id: number
  name: string
  quota: number
  sold: number
  fill_rate: number
}

export interface DashboardStats {
  total_users: number
  total_tickets_valid: number
  total_tickets_cancelled: number
  total_rooms_capacity: number
  categories: CategoryStat[]
  // Ventes : uniquement les commandes payées.
  revenue_total: number
  orders_paid: number
  orders_pending: number
  sales_by_day: DailySales[]
}

export interface DailySales {
  day: string
  tickets: number
  revenue: number
}

// Une page de résultats paginés (schéma Page[T] du backend).
export interface Page<T> {
  items: T[]
  total: number
}

export type OrderStatus = 'en_attente' | 'payé' | 'échoué' | 'annulé'
export type TicketStatus = 'valide' | 'utilisé' | 'annulé'

export interface AdminOrder {
  id: number
  customer_name: string
  customer_email: string
  customer_phone: string
  ticket_category_id: number
  category_name: string
  quantity: number
  total_amount: number
  status: OrderStatus
  payment_reference: string | null
  payment_status: string | null
  payment_method: string | null
  tickets_count: number
  created_at: string
}

export interface AdminTicket {
  id: number
  qr_code: string
  status: TicketStatus
  issued_at: string
  note: string | null
  order_id: number
  customer_name: string
  customer_email: string
  category_name: string
}

// Réponse de POST /tickets/{code}/verify (un succès marque le billet « utilisé »).
export interface TicketVerifyResult {
  ticket_id: number
  status: TicketStatus
  order_id: number
  valid: boolean
  message: string
  customer_name: string | null
  category_name: string | null
  note: string | null
}

export interface TicketCategory {
  id: number
  name: string
  price: number
  currency: string
  quota: number
  sale_start: string | null
  sale_end: string | null
  // Places encore disponibles (quota moins les commandes actives) et billets émis.
  remaining_quota: number
  sold: number
}

export type ReportStatus = 'new' | 'in_review' | 'resolved' | 'dismissed'

// Signalement (code de conduite) : anonyme, contact facultatif.
export interface ConductReport {
  id: number
  description: string
  contact_email: string | null
  incident_location: string | null
  status: ReportStatus
  internal_note: string | null
  created_at: string
}
