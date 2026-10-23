import { useState } from 'react'
import { Outlet, useLocation, useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Avatar, Badge, Button, Dropdown, Flex, Layout, Menu, Tag, Typography, theme } from 'antd'
import { LogoutOutlined, MenuFoldOutlined, MenuUnfoldOutlined, UserOutlined } from '@ant-design/icons'

import { api } from '../api/client'
import type { ConductReport } from '../api/types'
import { useAuth } from '../auth/AuthContext'
import { REPORTS_QUERY_KEY } from '../pages/reports/status'
import { NAV_ITEMS, ROLE_LABELS } from './navigation'

const { Header, Sider, Content } = Layout

export default function AdminLayout() {
  const { user, logout } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const { token } = theme.useToken()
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
          <Badge count={newReports} />
        </Flex>
      ) : (
        item.label
      ),
  }))
  const selected = NAV_ITEMS.find((item) => location.pathname.startsWith(item.path))?.path

  return (
    <Layout style={{ minHeight: '100vh' }}>
      <Sider
        collapsible
        collapsed={collapsed}
        onCollapse={setCollapsed}
        breakpoint="lg"
        collapsedWidth={64}
        trigger={null}
      >
        <div style={{ color: '#fff', fontWeight: 600, padding: '20px 16px', whiteSpace: 'nowrap', overflow: 'hidden' }}>
          {collapsed ? 'PyCon' : 'PyCon CI · Admin'}
        </div>
        <Menu
          theme="dark"
          mode="inline"
          selectedKeys={selected ? [selected] : []}
          items={items}
          onClick={({ key }) => navigate(key)}
        />
      </Sider>

      <Layout>
        <Header style={{ background: token.colorBgContainer, padding: '0 16px' }}>
          <Flex align="center" justify="space-between" style={{ height: '100%' }}>
            <Button
              type="text"
              icon={collapsed ? <MenuUnfoldOutlined /> : <MenuFoldOutlined />}
              onClick={() => setCollapsed(!collapsed)}
              aria-label={collapsed ? 'Déplier le menu' : 'Replier le menu'}
            />
            <Dropdown
              menu={{
                items: [{ key: 'logout', icon: <LogoutOutlined />, label: 'Se déconnecter' }],
                onClick: () => {
                  logout()
                  navigate('/login')
                },
              }}
            >
              <Flex align="center" gap={8} style={{ cursor: 'pointer' }}>
                <Avatar size="small" icon={<UserOutlined />} />
                <Typography.Text>{user.full_name || user.email}</Typography.Text>
                <Tag color="orange">{ROLE_LABELS[user.role]}</Tag>
              </Flex>
            </Dropdown>
          </Flex>
        </Header>

        <Content style={{ margin: 16 }}>
          <Outlet />
        </Content>
      </Layout>
    </Layout>
  )
}
