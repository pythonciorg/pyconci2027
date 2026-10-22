import { useState } from 'react'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { App, Alert, Button, Card, Flex, Form, Input, Modal, Select, Table, Tag, Typography } from 'antd'
import type { TableColumnsType } from 'antd'
import { useSearchParams } from 'react-router-dom'

import { api } from '../../api/client'
import type { AdminTicket, Page, TicketStatus } from '../../api/types'
import { useAuth } from '../../auth/AuthContext'
import { formatDateTime } from '../../format'
import { TICKET_STATUSES, TICKET_STATUS_META } from './status'

const PAGE_SIZE = 20

export default function TicketsPage() {
  const { message } = App.useApp()
  const queryClient = useQueryClient()
  const { user } = useAuth()
  // Seul un admin modifie un billet ; le staff consulte (l'API applique la même règle).
  const canEdit = user?.role === 'admin'
  // ?q= permet d'arriver ici depuis une commande, déjà filtré sur le client.
  const [searchParams] = useSearchParams()
  const [search, setSearch] = useState(searchParams.get('q') ?? '')
  const [status, setStatus] = useState<TicketStatus | undefined>()
  const [page, setPage] = useState(1)
  const [editing, setEditing] = useState<AdminTicket | null>(null)
  const [form] = Form.useForm<{ status: TicketStatus; note: string }>()

  const params = new URLSearchParams({ page: String(page), page_size: String(PAGE_SIZE) })
  if (search) params.set('q', search)
  if (status) params.set('status', status)

  const { data, isFetching, error } = useQuery({
    queryKey: ['admin-tickets', params.toString()],
    queryFn: () => api<Page<AdminTicket>>(`/admin/tickets?${params}`),
    placeholderData: keepPreviousData,
  })

  const updateTicket = useMutation({
    mutationFn: ({ id, ...body }: { id: number; status: TicketStatus; note: string }) =>
      api<AdminTicket>(`/admin/tickets/${id}`, { method: 'PATCH', body }),
    onSuccess: (updated) => {
      message.success(`Billet passé à « ${TICKET_STATUS_META[updated.status].label} »`)
      queryClient.invalidateQueries({ queryKey: ['admin-tickets'] })
      setEditing(null)
    },
    onError: (err) => message.error(err.message),
  })

  // Tout changement de filtre ramène à la première page.
  const resetPage = <T,>(setter: (value: T) => void) => (value: T) => {
    setter(value)
    setPage(1)
  }

  const openEdit = (ticket: AdminTicket) => {
    form.setFieldsValue({ status: ticket.status, note: ticket.note ?? '' })
    setEditing(ticket)
  }

  const columns: TableColumnsType<AdminTicket> = [
    {
      title: 'Code',
      dataIndex: 'qr_code',
      render: (code: string) => (
        <Typography.Text code copyable={{ text: code }}>
          {code.length > 14 ? `${code.slice(0, 8)}…` : code}
        </Typography.Text>
      ),
    },
    {
      title: 'Titulaire',
      key: 'customer',
      render: (_, row) => (
        <>
          <div>{row.customer_name}</div>
          <Typography.Text type="secondary">{row.customer_email}</Typography.Text>
        </>
      ),
    },
    { title: 'Catégorie', dataIndex: 'category_name', responsive: ['md'] },
    {
      title: 'Statut',
      dataIndex: 'status',
      width: 100,
      render: (value: TicketStatus) => (
        <Tag color={TICKET_STATUS_META[value].color}>{TICKET_STATUS_META[value].label}</Tag>
      ),
    },
    {
      title: 'Note',
      dataIndex: 'note',
      responsive: ['lg'],
      render: (note: string | null) => note && <Typography.Text type="secondary">{note}</Typography.Text>,
    },
    { title: 'Émis le', dataIndex: 'issued_at', width: 150, responsive: ['lg'], render: formatDateTime },
    ...(canEdit
      ? [
          {
            key: 'actions',
            width: 100,
            render: (_: unknown, row: AdminTicket) => <Button onClick={() => openEdit(row)}>Modifier</Button>,
          },
        ]
      : []),
  ]

  return (
    <Card title="Billets">
      {error && <Alert type="error" title={error.message} showIcon style={{ marginBottom: 16 }} />}

      <Flex wrap gap={12} style={{ marginBottom: 16 }}>
        <Input.Search
          placeholder="Nom, email ou code du billet"
          allowClear
          defaultValue={search}
          onSearch={resetPage(setSearch)}
          style={{ maxWidth: 300 }}
        />
        <Select<TicketStatus>
          placeholder="Tous les statuts"
          allowClear
          value={status}
          onChange={resetPage(setStatus)}
          options={TICKET_STATUSES.map((s) => ({ value: s, label: TICKET_STATUS_META[s].label }))}
          style={{ width: 160 }}
        />
      </Flex>

      <Table<AdminTicket>
        rowKey="id"
        columns={columns}
        dataSource={data?.items}
        loading={isFetching}
        pagination={{
          current: page,
          pageSize: PAGE_SIZE,
          total: data?.total,
          onChange: setPage,
          showSizeChanger: false,
          showTotal: (total) => `${total} billet${total > 1 ? 's' : ''}`,
        }}
        locale={{ emptyText: 'Aucun billet' }}
      />

      <Modal
        title={editing && `Billet de ${editing.customer_name}`}
        open={editing !== null}
        onCancel={() => setEditing(null)}
        okText="Enregistrer"
        cancelText="Annuler"
        confirmLoading={updateTicket.isPending}
        onOk={() => form.submit()}
        destroyOnHidden
      >
        <Form
          form={form}
          layout="vertical"
          onFinish={(values) => editing && updateTicket.mutate({ id: editing.id, ...values })}
        >
          <Form.Item name="status" label="Statut" rules={[{ required: true }]}>
            <Select options={TICKET_STATUSES.map((s) => ({ value: s, label: TICKET_STATUS_META[s].label }))} />
          </Form.Item>
          <Form.Item name="note" label="Note" extra="Par exemple la raison d'une annulation ou d'une remise à « valide ».">
            <Input.TextArea autoSize={{ minRows: 2, maxRows: 6 }} />
          </Form.Item>
        </Form>
      </Modal>
    </Card>
  )
}
