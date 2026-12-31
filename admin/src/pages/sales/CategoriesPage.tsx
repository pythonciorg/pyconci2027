import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { App, Alert, Button, Card, DatePicker, Form, Input, InputNumber, Modal, Progress, Table, Tag, Typography } from 'antd'
import type { TableColumnsType } from 'antd'
import { EditOutlined, PlusOutlined } from '@ant-design/icons'
import dayjs from 'dayjs'
import type { Dayjs } from 'dayjs'

import { api } from '../../api/client'
import type { TicketCategory } from '../../api/types'
import { formatXof } from '../../format'

interface CategoryForm {
  name: string
  price: number
  quota: number
  sale_start: Dayjs | null
  sale_end: Dayjs | null
}

function saleState(category: TicketCategory): { label: string; color: string } {
  const today = dayjs().format('YYYY-MM-DD')
  if (category.sale_start && today < category.sale_start) return { label: 'À venir', color: 'blue' }
  if (category.sale_end && today > category.sale_end) return { label: 'Terminée', color: 'default' }
  if (category.remaining_quota === 0) return { label: 'Complet', color: 'red' }
  return { label: 'Ouverte', color: 'green' }
}

const formatDay = (day: string | null) => (day ? dayjs(day).format('DD/MM/YYYY') : null)

// SasPay refuse les paiements d'un montant inférieur.
const MIN_PRICE = 200

export default function CategoriesPage() {
  const { message } = App.useApp()
  const queryClient = useQueryClient()
  // null : fenêtre fermée ; 'new' : création ; sinon la catégorie modifiée.
  const [editing, setEditing] = useState<TicketCategory | 'new' | null>(null)
  const [form] = Form.useForm<CategoryForm>()

  const { data = [], isLoading, error } = useQuery({
    queryKey: ['ticket-categories'],
    queryFn: () => api<TicketCategory[]>('/tickets/categories', { auth: false }),
  })

  const save = useMutation({
    mutationFn: (values: CategoryForm) => {
      const body = {
        name: values.name.trim(),
        price: values.price,
        quota: values.quota,
        sale_start: values.sale_start?.format('YYYY-MM-DD') ?? null,
        sale_end: values.sale_end?.format('YYYY-MM-DD') ?? null,
      }
      return editing === 'new' || editing === null
        ? api<TicketCategory>('/tickets/categories', { method: 'POST', body })
        : api<TicketCategory>(`/tickets/categories/${editing.id}`, { method: 'PUT', body })
    },
    onSuccess: (category) => {
      message.success(`Catégorie « ${category.name} » enregistrée`)
      queryClient.invalidateQueries({ queryKey: ['ticket-categories'] })
      queryClient.invalidateQueries({ queryKey: ['admin-stats'] })
      setEditing(null)
    },
    onError: (err) => message.error(err.message),
  })

  const open = (category: TicketCategory | 'new') => {
    form.resetFields()
    if (category !== 'new') {
      form.setFieldsValue({
        name: category.name,
        price: category.price,
        quota: category.quota,
        sale_start: category.sale_start ? dayjs(category.sale_start) : null,
        sale_end: category.sale_end ? dayjs(category.sale_end) : null,
      })
    }
    setEditing(category)
  }

  const reserved = editing && editing !== 'new' ? editing.quota - editing.remaining_quota : 0

  const columns: TableColumnsType<TicketCategory> = [
    {
      title: 'Catégorie',
      dataIndex: 'name',
      render: (name: string, row) => <Typography.Link onClick={() => open(row)}>{name}</Typography.Link>,
    },
    { title: 'Prix', dataIndex: 'price', width: 140, align: 'right', render: formatXof },
    {
      title: 'Places',
      key: 'places',
      width: 220,
      render: (_, row) => {
        const taken = row.quota - row.remaining_quota
        return (
          <>
            <Typography.Text>
              {taken} / {row.quota} réservées
            </Typography.Text>
            <Progress percent={Math.round((taken / row.quota) * 100)} size="small" showInfo={false} />
          </>
        )
      },
    },
    { title: 'Billets émis', dataIndex: 'sold', width: 110, align: 'right', responsive: ['md'] },
    {
      title: 'Période de vente',
      key: 'period',
      responsive: ['lg'],
      render: (_, row) => {
        const start = formatDay(row.sale_start)
        const end = formatDay(row.sale_end)
        if (start && end) return `du ${start} au ${end}`
        if (start) return `à partir du ${start}`
        if (end) return `jusqu'au ${end}`
        return <Typography.Text type="secondary">Sans limite</Typography.Text>
      },
    },
    {
      title: 'Vente',
      key: 'state',
      width: 100,
      render: (_, row) => {
        const state = saleState(row)
        return <Tag color={state.color}>{state.label}</Tag>
      },
    },
    {
      title: '',
      key: 'actions',
      width: 120,
      // Le clic sur la ligne ouvre déjà la même fenêtre.
      render: () => <Button icon={<EditOutlined />}>Modifier</Button>,
    },
  ]

  return (
    <Card
      title="Catégories de billets"
      extra={
        <Button type="primary" icon={<PlusOutlined />} onClick={() => open('new')}>
          Nouvelle catégorie
        </Button>
      }
    >
      {error && <Alert type="error" title={error.message} showIcon style={{ marginBottom: 16 }} />}

      <Table<TicketCategory>
        rowKey="id"
        columns={columns}
        dataSource={data}
        loading={isLoading}
        pagination={false}
        onRow={(row) => ({ onClick: () => open(row), style: { cursor: 'pointer' } })}
        locale={{ emptyText: 'Aucune catégorie : créez-en une pour ouvrir la billetterie' }}
      />

      <Modal
        title={editing === 'new' ? 'Nouvelle catégorie' : editing ? `Modifier « ${editing.name} »` : ''}
        open={editing !== null}
        onCancel={() => setEditing(null)}
        okText="Enregistrer"
        cancelText="Annuler"
        confirmLoading={save.isPending}
        onOk={() => form.submit()}
        forceRender
      >
        <Form form={form} layout="vertical" onFinish={(values) => save.mutate(values)}>
          <Form.Item name="name" label="Nom" rules={[{ required: true, whitespace: true, message: 'Nom obligatoire' }]}>
            <Input placeholder="Standard, Étudiant, VIP…" maxLength={150} />
          </Form.Item>
          <Form.Item
            name="price"
            label="Prix (FCFA)"
            rules={[
              { required: true, message: 'Prix obligatoire' },
              { type: 'number', min: MIN_PRICE, message: `Le prix minimum est de ${MIN_PRICE} FCFA (limite de SasPay)` },
            ]}
            extra="Prix payé par le client. Les frais de paiement sont retirés de la somme que vous recevez."
          >
            <InputNumber min={0} step={1000} style={{ width: '100%' }} />
          </Form.Item>
          <Form.Item
            name="quota"
            label="Nombre de places"
            rules={[{ required: true, message: 'Nombre de places obligatoire' }]}
            extra={reserved > 0 ? `${reserved} places déjà réservées : le quota ne peut pas descendre en dessous.` : undefined}
          >
            <InputNumber min={Math.max(1, reserved)} style={{ width: '100%' }} />
          </Form.Item>
          <Form.Item
            name="sale_start"
            label="Ouverture de la vente"
            extra="Vide : la vente est ouverte tout de suite."
          >
            <DatePicker format="DD/MM/YYYY" style={{ width: '100%' }} />
          </Form.Item>
          <Form.Item
            name="sale_end"
            label="Clôture de la vente (dernier jour inclus)"
            extra="Vide : pas de date de fin."
            dependencies={['sale_start']}
            rules={[
              ({ getFieldValue }) => ({
                validator: (_, value: Dayjs | null) => {
                  const start: Dayjs | null = getFieldValue('sale_start')
                  return value && start && value.isBefore(start, 'day')
                    ? Promise.reject(new Error("La clôture doit être après l'ouverture"))
                    : Promise.resolve()
                },
              }),
            ]}
          >
            <DatePicker format="DD/MM/YYYY" style={{ width: '100%' }} />
          </Form.Item>
        </Form>
      </Modal>
    </Card>
  )
}
