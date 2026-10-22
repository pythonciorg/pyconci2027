import { useQuery } from '@tanstack/react-query'
import { Alert, Card, Col, Empty, Flex, Progress, Row, Statistic, Typography, theme } from 'antd'
import { useNavigate } from 'react-router-dom'
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import dayjs from 'dayjs'

import { api } from '../api/client'
import { formatXof } from '../format'
import type { CFPSubmission, DailySales, DashboardStats } from '../api/types'
import { STATUSES, STATUS_META } from './cfp/status'

function SalesTooltip({ active, payload }: { active?: boolean; payload?: { payload: DailySales }[] }) {
  const { token } = theme.useToken()
  if (!active || !payload?.length) return null
  const day = payload[0].payload
  return (
    <div
      style={{
        background: token.colorBgElevated,
        boxShadow: token.boxShadowSecondary,
        borderRadius: token.borderRadius,
        padding: '8px 12px',
      }}
    >
      <Typography.Text strong>{dayjs(day.day).format('dddd D MMMM')}</Typography.Text>
      <div>
        {day.tickets} billet{day.tickets > 1 ? 's' : ''} · {formatXof(day.revenue)}
      </div>
    </div>
  )
}

export default function DashboardPage() {
  const navigate = useNavigate()
  const { token } = theme.useToken()
  const statusColors: Record<CFPSubmission['status'], string> = {
    soumis: token.colorPrimary,
    en_revue: token.colorWarning,
    accepté: token.colorSuccess,
    refusé: token.colorError,
  }
  const stats = useQuery({ queryKey: ['admin-stats'], queryFn: () => api<DashboardStats>('/admin/stats/') })
  const submissions = useQuery({
    queryKey: ['cfp-submissions'],
    queryFn: () => api<CFPSubmission[]>('/cfp/submissions'),
  })

  const error = stats.error ?? submissions.error
  const cfpCount = (status: CFPSubmission['status']) =>
    (submissions.data ?? []).filter((s) => s.status === status).length

  const salesFigures = [
    { label: "Chiffre d'affaires", value: formatXof(stats.data?.revenue_total ?? 0) },
    { label: 'Commandes payées', value: stats.data?.orders_paid ?? 0 },
    { label: 'Commandes en attente', value: stats.data?.orders_pending ?? 0 },
  ]

  const keyFigures = [
    { label: 'Comptes inscrits', value: stats.data?.total_users },
    { label: 'Billets valides', value: stats.data?.total_tickets_valid },
    { label: 'Billets annulés', value: stats.data?.total_tickets_cancelled },
    { label: 'Places en salles', value: stats.data?.total_rooms_capacity },
  ]

  return (
    <Flex vertical gap={16}>
      <Typography.Title level={3} style={{ margin: 0 }}>
        Tableau de bord
      </Typography.Title>

      {error && <Alert type="error" title={error.message} showIcon />}

      <Row gutter={[16, 16]}>
        {keyFigures.map((figure) => (
          <Col key={figure.label} xs={12} lg={6}>
            <Card loading={stats.isLoading}>
              <Statistic title={figure.label} value={figure.value ?? 0} />
            </Card>
          </Col>
        ))}
      </Row>

      <Row gutter={[16, 16]}>
        {salesFigures.map((figure) => (
          <Col key={figure.label} xs={24} sm={8}>
            <Card loading={stats.isLoading}>
              <Statistic title={figure.label} value={figure.value} />
            </Card>
          </Col>
        ))}
      </Row>

      <Card title="Billets vendus par jour" loading={stats.isLoading}>
        {stats.data?.sales_by_day.length ? (
          <ResponsiveContainer width="100%" height={260}>
            <BarChart data={stats.data.sales_by_day} margin={{ top: 8, right: 8, left: -16, bottom: 0 }}>
              <CartesianGrid vertical={false} stroke={token.colorBorderSecondary} />
              <XAxis
                dataKey="day"
                tickFormatter={(day: string) => dayjs(day).format('DD/MM')}
                tick={{ fill: token.colorTextSecondary, fontSize: 12 }}
                axisLine={{ stroke: token.colorBorder }}
                tickLine={false}
              />
              <YAxis
                allowDecimals={false}
                tick={{ fill: token.colorTextSecondary, fontSize: 12 }}
                axisLine={false}
                tickLine={false}
              />
              <Tooltip content={<SalesTooltip />} cursor={{ fill: token.colorFillTertiary }} />
              <Bar dataKey="tickets" fill={token.colorPrimary} radius={[4, 4, 0, 0]} maxBarSize={32} />
            </BarChart>
          </ResponsiveContainer>
        ) : (
          <Empty description="Aucune vente payée pour l'instant" />
        )}
      </Card>

      <Row gutter={[16, 16]}>
        <Col xs={24} lg={12}>
          <Card title="Remplissage des billets" loading={stats.isLoading} style={{ height: '100%' }}>
            {stats.data?.categories.length ? (
              <Flex vertical gap={12}>
                {stats.data.categories.map((cat) => (
                  <div key={cat.category_id}>
                    <Flex justify="space-between">
                      <Typography.Text strong>{cat.name}</Typography.Text>
                      <Typography.Text type="secondary">
                        {cat.sold} / {cat.quota}
                      </Typography.Text>
                    </Flex>
                    <Progress percent={Math.round(cat.fill_rate)} />
                  </div>
                ))}
              </Flex>
            ) : (
              <Empty description="Aucune catégorie de billets" />
            )}
          </Card>
        </Col>

        <Col xs={24} lg={12}>
          <Card
            title="Propositions CFP"
            loading={submissions.isLoading}
            extra={<Typography.Link onClick={() => navigate('/cfp')}>Tout voir</Typography.Link>}
            style={{ height: '100%' }}
          >
            <Row gutter={[16, 16]}>
              {STATUSES.map((status) => (
                <Col key={status} xs={12}>
                  <Statistic
                    title={STATUS_META[status].label}
                    value={cfpCount(status)}
                    styles={{ content: { color: statusColors[status] } }}
                  />
                </Col>
              ))}
            </Row>
          </Card>
        </Col>
      </Row>
    </Flex>
  )
}
