import { useState } from 'react'
import { keepPreviousData, useMutation, useQuery } from '@tanstack/react-query'
import { App, Alert, Button, Card, Descriptions, Drawer, Flex, Input, Popconfirm, Select, Table, Tag, Typography } from 'antd'
import { DownloadOutlined, MailOutlined } from '@ant-design/icons'
import type { TableColumnsType } from 'antd'
import { useNavigate } from 'react-router-dom'

import { api } from '../../api/client'
import type { AdminOrder, OrderStatus, Page, TicketCategory } from '../../api/types'
import { formatDateTime, formatXof } from '../../format'
import { ORDER_STATUSES, ORDER_STATUS_META } from './status'

const PAGE_SIZE = 20

export default function OrdersPage() {
  const { message } = App.useApp()
  const navigate = useNavigate()
  const [search, setSearch] = useState('')
  const [status, setStatus] = useState<OrderStatus | undefined>()
  const [categoryId, setCategoryId] = useState<number | undefined>()
  const [page, setPage] = useState(1)
  const [selected, setSelected] = useState<AdminOrder | null>(null)

  const params = new URLSearchParams({ page: String(page), page_size: String(PAGE_SIZE) })
  if (search) params.set('q', search)
  if (status) params.set('status', status)
  if (categoryId) params.set('category_id', String(categoryId))

  const { data, isFetching, error } = useQuery({
    queryKey: ['admin-orders', params.toString()],
    queryFn: () => api<Page<AdminOrder>>(`/admin/orders?${params}`),
    placeholderData: keepPreviousData,
  })
  const categories = useQuery({
    queryKey: ['ticket-categories'],
    queryFn: () => api<TicketCategory[]>('/tickets/categories', { auth: false }),
  })

  const resendTickets = useMutation({
    mutationFn: (order: AdminOrder) =>
      api<{ detail: string }>(`/admin/orders/${order.id}/resend-tickets`, { method: 'POST' }),
    onSuccess: (data) => message.success(data.detail),
    onError: (err) => message.error(err.message),
  })

  const downloadTickets = useMutation({
    mutationFn: (order: AdminOrder) =>
      api<Blob>(`/admin/orders/${order.id}/tickets.pdf`, { responseType: 'blob' }),
    onSuccess: (pdf, order) => {
      const url = URL.createObjectURL(pdf)
      const link = document.createElement('a')
      link.href = url
      link.download = `billets_commande_${order.id}.pdf`
      link.click()
      URL.revokeObjectURL(url)
    },
    onError: (err) => message.error(err.message),
  })

  // Tout changement de filtre ramène à la première page.
  const resetPage = <T,>(setter: (value: T) => void) => (value: T) => {
    setter(value)
    setPage(1)
  }

  const columns: TableColumnsType<AdminOrder> = [
    { title: 'N°', dataIndex: 'id', width: 70 },
    {
      title: 'Client',
      key: 'customer',
      render: (_, row) => (
        <>
          <Typography.Link onClick={() => setSelected(row)}>{row.customer_name}</Typography.Link>
          <div>
            <Typography.Text type="secondary">{row.customer_email}</Typography.Text>
          </div>
        </>
      ),
    },
    {
      title: 'Billets',
      key: 'tickets',
      responsive: ['md'],
      render: (_, row) => `${row.quantity} × ${row.category_name}`,
    },
    { title: 'Montant', dataIndex: 'total_amount', width: 140, align: 'right', render: formatXof },
    {
      title: 'Statut',
      dataIndex: 'status',
      width: 110,
      render: (value: OrderStatus) => <Tag color={ORDER_STATUS_META[value].color}>{ORDER_STATUS_META[value].label}</Tag>,
    },
    { title: 'Date', dataIndex: 'created_at', width: 150, responsive: ['lg'], render: formatDateTime },
  ]

  return (
    <Card title="Commandes">
      {error && <Alert type="error" title={error.message} showIcon style={{ marginBottom: 16 }} />}

      <Flex wrap gap={12} style={{ marginBottom: 16 }}>
        <Input.Search
          placeholder="Nom, email, téléphone, référence"
          allowClear
          onSearch={resetPage(setSearch)}
          style={{ maxWidth: 300 }}
        />
        <Select<OrderStatus>
          placeholder="Tous les statuts"
          allowClear
          value={status}
          onChange={resetPage(setStatus)}
          options={ORDER_STATUSES.map((s) => ({ value: s, label: ORDER_STATUS_META[s].label }))}
          style={{ width: 160 }}
        />
        <Select<number>
          placeholder="Toutes les catégories"
          allowClear
          value={categoryId}
          onChange={resetPage(setCategoryId)}
          loading={categories.isLoading}
          options={categories.data?.map((c) => ({ value: c.id, label: c.name }))}
          style={{ width: 190 }}
        />
      </Flex>

      <Table<AdminOrder>
        rowKey="id"
        columns={columns}
        dataSource={data?.items}
        loading={isFetching}
        onRow={(row) => ({ onClick: () => setSelected(row), style: { cursor: 'pointer' } })}
        pagination={{
          current: page,
          pageSize: PAGE_SIZE,
          total: data?.total,
          onChange: setPage,
          showSizeChanger: false,
          showTotal: (total) => `${total} commande${total > 1 ? 's' : ''}`,
        }}
        locale={{ emptyText: 'Aucune commande' }}
      />

      <Drawer
        title={selected && `Commande n° ${selected.id}`}
        open={selected !== null}
        onClose={() => setSelected(null)}
        size={480}
        extra={
          selected && (
            <Tag color={ORDER_STATUS_META[selected.status].color}>{ORDER_STATUS_META[selected.status].label}</Tag>
          )
        }
      >
        {selected && (
          <Flex vertical gap={24}>
            <Descriptions column={1} size="small" bordered title="Client">
              <Descriptions.Item label="Nom">{selected.customer_name}</Descriptions.Item>
              <Descriptions.Item label="Email">
                <Typography.Link href={`mailto:${selected.customer_email}`}>{selected.customer_email}</Typography.Link>
              </Descriptions.Item>
              <Descriptions.Item label="Téléphone">{selected.customer_phone}</Descriptions.Item>
            </Descriptions>

            <Descriptions column={1} size="small" bordered title="Achat">
              <Descriptions.Item label="Catégorie">{selected.category_name}</Descriptions.Item>
              <Descriptions.Item label="Quantité">{selected.quantity}</Descriptions.Item>
              <Descriptions.Item label="Montant">{formatXof(selected.total_amount)}</Descriptions.Item>
              {selected.promo_code && <Descriptions.Item label="Code d’invitation">{selected.promo_code}</Descriptions.Item>}
              <Descriptions.Item label="Passée le">{formatDateTime(selected.created_at)}</Descriptions.Item>
              <Descriptions.Item label="Billets émis">
                {selected.tickets_count > 0 ? (
                  <Typography.Link onClick={() => navigate(`/tickets?q=${encodeURIComponent(selected.customer_email)}`)}>
                    {selected.tickets_count} — voir les billets
                  </Typography.Link>
                ) : (
                  0
                )}
              </Descriptions.Item>
            </Descriptions>

            {selected.status === 'payé' && selected.tickets_count > 0 && (
              <Flex wrap gap={8}>
                <Popconfirm
                  title="Renvoyer les billets ?"
                  description={`Un email avec le PDF sera envoyé à ${selected.customer_email}.`}
                  okText="Renvoyer"
                  cancelText="Annuler"
                  onConfirm={() => resendTickets.mutateAsync(selected)}
                >
                  <Button icon={<MailOutlined />} loading={resendTickets.isPending}>
                    Renvoyer les billets
                  </Button>
                </Popconfirm>
                <Button
                  icon={<DownloadOutlined />}
                  loading={downloadTickets.isPending}
                  onClick={() => downloadTickets.mutate(selected)}
                >
                  Télécharger le PDF
                </Button>
              </Flex>
            )}

            <Descriptions column={1} size="small" bordered title="Paiement">
              <Descriptions.Item label="Référence">{selected.payment_reference ?? '—'}</Descriptions.Item>
              <Descriptions.Item label="Statut">{selected.payment_status ?? '—'}</Descriptions.Item>
              <Descriptions.Item label="Moyen">{selected.payment_method ?? '—'}</Descriptions.Item>
            </Descriptions>
          </Flex>
        )}
      </Drawer>
    </Card>
  )
}
