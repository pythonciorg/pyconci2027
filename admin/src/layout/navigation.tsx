import type { ReactNode } from 'react'
import {
  CalendarOutlined,
  DashboardOutlined,
  GiftOutlined,
  IdcardOutlined,
  MailOutlined,
  SafetyOutlined,
  TagsOutlined,
  QrcodeOutlined,
  ScanOutlined,
  ShoppingCartOutlined,
  SolutionOutlined,
  TeamOutlined,
} from '@ant-design/icons'

import type { Role } from '../api/types'

export interface NavItem {
  path: string
  label: string
  icon: ReactNode
  // Rôles qui voient l'entrée dans le menu (et peuvent ouvrir la page).
  roles: Role[]
}

// Pour ajouter un module : une entrée ici + une <Route> dans App.tsx.
export const NAV_ITEMS: NavItem[] = [
  { path: '/dashboard', label: 'Tableau de bord', icon: <DashboardOutlined />, roles: ['admin'] },
  { path: '/cfp', label: 'Propositions CFP', icon: <SolutionOutlined />, roles: ['admin', 'moderator', 'staff'] },
  { path: '/speakers', label: 'Speakers', icon: <IdcardOutlined />, roles: ['admin', 'staff'] },
  { path: '/letters', label: 'Courriers', icon: <MailOutlined />, roles: ['admin'] },
  { path: '/program', label: 'Programme', icon: <CalendarOutlined />, roles: ['admin', 'staff'] },
  { path: '/categories', label: 'Catégories de billets', icon: <TagsOutlined />, roles: ['admin'] },
  { path: '/promo-codes', label: 'Codes d’invitation', icon: <GiftOutlined />, roles: ['admin'] },
  { path: '/orders', label: 'Commandes', icon: <ShoppingCartOutlined />, roles: ['admin'] },
  { path: '/scan', label: 'Contrôle des billets', icon: <ScanOutlined />, roles: ['admin', 'staff'] },
  { path: '/tickets', label: 'Billets', icon: <QrcodeOutlined />, roles: ['admin', 'staff'] },
  { path: '/reports', label: 'Signalements', icon: <SafetyOutlined />, roles: ['admin'] },
  { path: '/users', label: 'Utilisateurs', icon: <TeamOutlined />, roles: ['admin'] },
]

export const ROLE_LABELS: Record<Role, string> = {
  admin: 'Administrateur',
  moderator: 'Modérateur',
  staff: 'Staff',
  participant: 'Participant',
}

export function homePathFor(role: Role): string {
  return NAV_ITEMS.find((item) => item.roles.includes(role))?.path ?? '/login'
}
