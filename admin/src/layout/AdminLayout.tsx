import { useState } from 'react'
import { Outlet, useLocation, useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Avatar, Badge, Button, ConfigProvider, Flex, Grid, Input, Layout, Menu, Typography } from 'antd'
import { LogoutOutlined, MenuFoldOutlined, MenuUnfoldOutlined, SearchOutlined } from '@ant-design/icons'

import { api } from '../api/client'
import type { ConductReport } from '../api/types'
import { useAuth } from '../auth/AuthContext'
import { REPORTS_QUERY_KEY } from '../pages/reports/status'
import { BRAND } from '../theme'
import { NAV_ITEMS, ROLE_LABELS } from './navigation'

const { Sider, Content } = Layout

function initials(name: string) {
  const parts = name.trim().split(/\s+/)
  return ((parts[0]?.[0] ?? '') + (parts.length > 1 ? parts[parts.length - 1][0] : '')).toUpperCase()
}

export default function AdminLayout() {
  const { user, logout } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const screens = Grid.useBreakpoint()
  const [collapsed, setCollapsed] = useState(false)

  // Signalements à traiter, affichés dans le menu (admins seulement, rafraîchi chaque minute).
  const reports = useQuery({
    queryKey: REPORTS_QUERY_KEY,
    queryFn: () => api<ConductReport[]>('/conduct-reports/'),
    enabled: user?.role === 'admin',
    refetchInterval: 60_000,
  })
  const newReports = reports.data?.filter((r) => r.status === 'new').length ?? 0

  if (!user) return null

  // Le menu ne montre que les modules autorisés pour le rôle connecté.
  const items = NAV_ITEMS.filter((item) => item.roles.includes(user.role)).map((item) => ({
    key: item.path,
    icon: item.icon,
    label:
      item.path === '/reports' && newReports > 0 ? (
        <Flex justify="space-between" align="center">
          {item.label}
          <Badge count={newReports} color={BRAND.amber} style={{ color: BRAND.green, boxShadow: 'none' }} />
        </Flex>
      ) : (
        item.label
      ),
  }))
  const selected = NAV_ITEMS.find((item) => location.pathname.startsWith(item.path))?.path
  // La recherche rapide ouvre l'écran Billets : réservée aux rôles qui y ont accès.
  const canSearchTickets = user.role === 'admin' || user.role === 'staff'
  const displayName = user.full_name || user.email

  const handleLogout = () => {
    logout()
    navigate('/login')
  }

  return (
    <Layout style={{ minHeight: '100vh' }}>
      <Sider
        width={248}
        collapsible
        collapsed={collapsed}
        onCollapse={setCollapsed}
        breakpoint="lg"
        collapsedWidth={72}
        trigger={null}
        style={{ position: 'sticky', top: 0, height: '100vh', overflow: 'auto' }}
      >
        <Flex vertical style={{ height: '100%' }}>
          {collapsed ? (
            <img src="/favicon.png" alt="PyCon CI" style={{ width: 40, height: 40, margin: '20px auto 16px' }} />
          ) : (
            <div style={{ background: BRAND.white, borderRadius: 16, margin: '20px 16px 24px', padding: '10px 12px' }}>
              <img src="/logos.png" alt="PyCon Abidjan 2027" style={{ width: '100%', display: 'block' }} />
            </div>
          )}

          <Menu
            theme="dark"
            mode="inline"
            selectedKeys={selected ? [selected] : []}
            items={items}
            onClick={({ key }) => navigate(key)}
            style={{ flex: 1, borderInlineEnd: 'none', fontWeight: 500 }}
          />

          <div style={{ padding: collapsed ? '16px 12px 24px' : '16px 20px 24px' }}>
            <Button
              block
              shape="round"
              size="large"
              icon={<LogoutOutlined />}
              onClick={handleLogout}
              aria-label="Se déconnecter"
              style={{ background: BRAND.amber, borderColor: BRAND.amber, color: BRAND.green, fontWeight: 600 }}
            >
              {!collapsed && 'Déconnexion'}
            </Button>
          </div>
        </Flex>
      </Sider>

      <Layout>
        <Flex
          align="center"
          gap={12}
          style={{
            background: BRAND.amber,
            borderRadius: 16,
            margin: '16px 16px 0',
            padding: '10px 14px',
            minHeight: 60,
          }}
        >
          <Button
            type="text"
            icon={collapsed ? <MenuUnfoldOutlined /> : <MenuFoldOutlined />}
            onClick={() => setCollapsed(!collapsed)}
            aria-label={collapsed ? 'Déplier le menu' : 'Replier le menu'}
            style={{ color: BRAND.green }}
          />
          {canSearchTickets && (
            <ConfigProvider theme={{ token: { colorTextPlaceholder: 'rgba(17, 49, 44, 0.7)' } }}>
            <Input
              allowClear
              prefix={<SearchOutlined style={{ color: BRAND.green }} />}
              placeholder="Rechercher un billet : nom, email ou code"
              variant="borderless"
              onPressEnter={(e) => {
                const q = e.currentTarget.value.trim()
                if (q) navigate(`/tickets?q=${encodeURIComponent(q)}`)
              }}
              style={{
                maxWidth: 380,
                borderRadius: 999,
                border: `1.5px solid ${BRAND.green}`,
                background: 'rgba(255, 255, 255, 0.55)',
              }}
            />
            </ConfigProvider>
          )}

          <Flex align="center" gap={10} style={{ marginLeft: 'auto' }}>
            {screens.md && (
              <div style={{ textAlign: 'right', lineHeight: 1.25 }}>
                <Typography.Text strong style={{ color: BRAND.green, display: 'block' }}>
                  {displayName}
                </Typography.Text>
                <Typography.Text style={{ color: BRAND.green, fontSize: 12, opacity: 0.8 }}>
                  {ROLE_LABELS[user.role]}
                </Typography.Text>
              </div>
            )}
            <Avatar
              size={40}
              style={{ background: BRAND.green, color: BRAND.amber, fontWeight: 600, border: `2px solid ${BRAND.white}` }}
            >
              {initials(displayName)}
            </Avatar>
          </Flex>
        </Flex>

        <Content style={{ margin: 16 }}>
          <Outlet />
        </Content>
      </Layout>
    </Layout>
  )
}
