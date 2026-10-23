import type { ReactNode } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Alert, Card, Col, Empty, Flex, Row, Typography } from 'antd'
import { QrcodeOutlined, TeamOutlined, WalletOutlined } from '@ant-design/icons'
import { useNavigate } from 'react-router-dom'
import { Area, AreaChart, CartesianGrid, Cell, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import dayjs from 'dayjs'

import { api } from '../api/client'
import type { CFPSubmission, DailySales, DashboardStats, SubmissionStatus } from '../api/types'
import { formatXof } from '../format'
import { BRAND, CHART } from '../theme'
import { STATUSES, STATUS_META } from './cfp/status'

// Ordre fixe des parts de l'anneau (palette vérifiée dans cet ordre).
const CFP_COLORS: Record<SubmissionStatus, string> = {
  soumis: CHART.blue,
  en_revue: CHART.amber,
  accepté: CHART.green,
  refusé: CHART.red,
}

// Une journée par point, y compris les jours sans vente, sur 90 jours au plus.
function fillDays(sales: DailySales[]): DailySales[] {
  if (!sales.length) return []
  const byDay = new Map(sales.map((s) => [s.day, s]))
  const last = dayjs().isAfter(sales[sales.length - 1].day) ? dayjs() : dayjs(sales[sales.length - 1].day)
  let day = dayjs(sales[0].day)
  if (last.diff(day, 'day') > 90) day = last.subtract(90, 'day')
  const days: DailySales[] = []
  while (!day.isAfter(last, 'day')) {
    const key = day.format('YYYY-MM-DD')
    days.push(byDay.get(key) ?? { day: key, tickets: 0, revenue: 0 })
    day = day.add(1, 'day')
  }
  return days
}

function StatCard(props: { icon: ReactNode; label: string; value: ReactNode; hint: ReactNode; highlight?: boolean; loading: boolean }) {
  const { icon, label, value, hint, highlight, loading } = props
  const ink = highlight ? BRAND.white : BRAND.green
  return (
    <Card
      loading={loading}
      style={{ height: '100%', background: highlight ? BRAND.green : BRAND.white, borderColor: highlight ? BRAND.green : '#dfe4e2' }}
      styles={{ body: { padding: 18 } }}
    >
      <Flex gap={14} align="center">
        <Flex
          align="center"
          justify="center"
          style={{
            width: 44,
            height: 44,
            flex: 'none',
            borderRadius: '50%',
            background: highlight ? BRAND.amber : 'rgba(255, 188, 85, 0.25)',
            color: BRAND.green,
            fontSize: 20,
          }}
        >
          {icon}
        </Flex>
        <div style={{ minWidth: 0 }}>
          <div style={{ color: ink, opacity: 0.75, fontSize: 13 }}>{label}</div>
          <div style={{ color: ink, fontSize: 24, fontWeight: 700, lineHeight: 1.2 }}>{value}</div>
        </div>
      </Flex>
      <div style={{ color: ink, opacity: 0.7, fontSize: 12, marginTop: 10 }}>{hint}</div>
    </Card>
  )
}

function SalesTooltip({ active, payload }: { active?: boolean; payload?: { payload: DailySales }[] }) {
  if (!active || !payload?.length) return null
  const day = payload[0].payload
  return (
    <div style={{ background: BRAND.green, color: BRAND.white, borderRadius: 10, padding: '8px 12px', fontSize: 13 }}>
      <div style={{ fontWeight: 600 }}>{dayjs(day.day).format('dddd D MMMM')}</div>
      <div>
        {day.tickets} billet{day.tickets > 1 ? 's' : ''} · {formatXof(day.revenue)}
      </div>
    </div>
  )
}

const plural = (n: number, word: string) => `${n} ${word}${n > 1 ? 's' : ''}`

const cardTitle = (title: string) => <span style={{ fontSize: 18, fontWeight: 600, color: BRAND.green }}>{title}</span>

export default function DashboardPage() {
  const navigate = useNavigate()
  const stats = useQuery({ queryKey: ['admin-stats'], queryFn: () => api<DashboardStats>('/admin/stats/') })
  const submissions = useQuery({
    queryKey: ['cfp-submissions'],
    queryFn: () => api<CFPSubmission[]>('/cfp/submissions'),
  })

  const error = stats.error ?? submissions.error
  const data = stats.data
  const sales = fillDays(data?.sales_by_day ?? [])
  const cfpSlices = STATUSES.map((status) => ({
    status,
    label: STATUS_META[status].label,
    value: (submissions.data ?? []).filter((s) => s.status === status).length,
  }))
  const cfpTotal = submissions.data?.length ?? 0

  return (
    <Flex vertical gap={16}>
      {error && <Alert type="error" title={error.message} showIcon />}

      <Row gutter={[16, 16]}>
        <Col xs={24} xl={16}>
          <Flex vertical gap={16}>
            <Row gutter={[16, 16]}>
              <Col xs={24} sm={8}>
                <StatCard
                  loading={stats.isLoading}
                  icon={<TeamOutlined />}
                  label="Comptes inscrits"
                  value={(data?.total_users ?? 0).toLocaleString('fr-FR')}
                  hint={`${data?.total_rooms_capacity ?? 0} places en salles`}
                />
              </Col>
              <Col xs={24} sm={8}>
                <StatCard
                  loading={stats.isLoading}
                  icon={<QrcodeOutlined />}
                  label="Billets valides"
                  value={(data?.total_tickets_valid ?? 0).toLocaleString('fr-FR')}
                  hint={`${plural(data?.total_tickets_cancelled ?? 0, 'annulé')} · ${plural(data?.orders_pending ?? 0, 'commande')} en attente`}
                />
              </Col>
              <Col xs={24} sm={8}>
                <StatCard
                  highlight
                  loading={stats.isLoading}
                  icon={<WalletOutlined />}
                  label="Chiffre d'affaires"
                  value={formatXof(data?.revenue_total ?? 0)}
                  hint={plural(data?.orders_paid ?? 0, 'commande') + (data?.orders_paid === 1 ? ' payée' : ' payées')}
                />
              </Col>
            </Row>

            <Card title={cardTitle('Billets vendus par jour')} loading={stats.isLoading}>
              {sales.length ? (
                <ResponsiveContainer width="100%" height={280}>
                  <AreaChart data={sales} margin={{ top: 8, right: 8, left: -16, bottom: 0 }}>
                    <defs>
                      <linearGradient id="salesFill" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="0%" stopColor={CHART.single} stopOpacity={0.35} />
                        <stop offset="100%" stopColor={CHART.single} stopOpacity={0.02} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid vertical={false} stroke="#e6eae8" />
                    <XAxis
                      dataKey="day"
                      tickFormatter={(day: string) => dayjs(day).format('D MMM')}
                      tick={{ fill: '#5f6b67', fontSize: 12 }}
                      axisLine={{ stroke: '#cfd6d3' }}
                      tickLine={false}
                      minTickGap={24}
                    />
                    <YAxis allowDecimals={false} tick={{ fill: '#5f6b67', fontSize: 12 }} axisLine={false} tickLine={false} />
                    <Tooltip content={<SalesTooltip />} cursor={{ stroke: BRAND.amber, strokeWidth: 2 }} />
                    <Area
                      type="monotone"
                      dataKey="tickets"
                      stroke={CHART.single}
                      strokeWidth={2}
                      fill="url(#salesFill)"
                      activeDot={{ r: 5, fill: BRAND.amber, stroke: BRAND.white, strokeWidth: 2 }}
                    />
                  </AreaChart>
                </ResponsiveContainer>
              ) : (
                <Empty description="Aucune vente payée pour l'instant" />
              )}
            </Card>
          </Flex>
        </Col>

        <Col xs={24} xl={8}>
          <Flex vertical gap={16}>
            <Card
              title={cardTitle('Propositions CFP')}
              loading={submissions.isLoading}
              extra={<Typography.Link onClick={() => navigate('/cfp')}>Tout voir</Typography.Link>}
            >
              {cfpTotal ? (
                <Flex align="center" gap={16} wrap>
                  <div style={{ position: 'relative', width: 160, height: 160, flex: 'none' }}>
                    <ResponsiveContainer width="100%" height="100%">
                      <PieChart>
                        <Pie
                          data={cfpSlices}
                          dataKey="value"
                          nameKey="label"
                          innerRadius={54}
                          outerRadius={78}
                          paddingAngle={cfpSlices.filter((s) => s.value).length > 1 ? 2 : 0}
                          cornerRadius={4}
                          stroke={BRAND.white}
                          strokeWidth={2}
                          startAngle={90}
                          endAngle={-270}
                        >
                          {cfpSlices.map((slice) => (
                            <Cell key={slice.status} fill={CFP_COLORS[slice.status]} />
                          ))}
                        </Pie>
                        <Tooltip formatter={(value, name) => [value, name]} />
                      </PieChart>
                    </ResponsiveContainer>
                    <Flex
                      vertical
                      align="center"
                      justify="center"
                      style={{ position: 'absolute', inset: 0, pointerEvents: 'none' }}
                    >
                      <span style={{ fontSize: 12, color: '#5f6b67' }}>Total</span>
                      <span style={{ fontSize: 26, fontWeight: 700, color: BRAND.green, lineHeight: 1 }}>{cfpTotal}</span>
                    </Flex>
                  </div>
                  <Flex vertical gap={8} style={{ flex: 1, minWidth: 140 }}>
                    {cfpSlices.map((slice) => (
                      <Flex key={slice.status} align="center" gap={8}>
                        <span style={{ width: 10, height: 10, borderRadius: 2, background: CFP_COLORS[slice.status] }} />
                        <span style={{ flex: 1 }}>{slice.label}</span>
                        <strong style={{ color: BRAND.green }}>{slice.value}</strong>
                      </Flex>
                    ))}
                  </Flex>
                </Flex>
              ) : (
                <Empty description="Aucune proposition" />
              )}
            </Card>

            <Card
              title={cardTitle('Remplissage des billets')}
              loading={stats.isLoading}
              extra={<Typography.Link onClick={() => navigate('/categories')}>Gérer</Typography.Link>}
            >
              {data?.categories.length ? (
                <Flex vertical gap={18}>
                  {data.categories.map((cat) => {
                    const percent = Math.min(Math.round(cat.fill_rate), 100)
                    return (
                      <div key={cat.category_id}>
                        <Flex justify="space-between" style={{ marginBottom: 6 }}>
                          <span style={{ fontWeight: 500 }}>{cat.name}</span>
                          <span style={{ color: '#5f6b67', fontSize: 13 }}>
                            {cat.sold} / {cat.quota} · <strong style={{ color: BRAND.green }}>{percent} %</strong>
                          </span>
                        </Flex>
                        <div style={{ height: 6, borderRadius: 3, background: '#e6eae8' }}>
                          <div
                            style={{
                              width: `${percent}%`,
                              minWidth: percent > 0 ? 6 : 0,
                              height: '100%',
                              borderRadius: 3,
                              background: BRAND.green,
                            }}
                          />
                        </div>
                      </div>
                    )
                  })}
                </Flex>
              ) : (
                <Empty description="Aucune catégorie de billets" />
              )}
            </Card>
          </Flex>
        </Col>
      </Row>
    </Flex>
  )
}
