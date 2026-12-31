import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Alert, App, Button, Card, DatePicker, Form, Input, InputNumber, Modal, Select, Switch, Table, Tag, Typography } from 'antd'
import type { TableColumnsType } from 'antd'
import { EditOutlined, PlusOutlined } from '@ant-design/icons'
import dayjs from 'dayjs'
import type { Dayjs } from 'dayjs'

import { api } from '../../api/client'
import type { PromoCode, TicketCategory } from '../../api/types'

interface CodeForm {
  code?: string
  label?: string
  ticket_category_id: number
  max_uses: number
  speakers_only: boolean
  expires_on: Dayjs | null
}

export default function PromoCodesPage() {
  const { message } = App.useApp()
  const queryClient = useQueryClient()
  // null : fenêtre fermée ; 'new' : création ; sinon le code modifié.
  const [editing, setEditing] = useState<PromoCode | 'new' | null>(null)
  const [form] = Form.useForm<CodeForm>()
  const isNew = editing === 'new'

  const { data = [], isLoading, error } = useQuery({
    queryKey: ['promo-codes'],
    queryFn: () => api<PromoCode[]>('/admin/promo-codes'),
  })
  const categories = useQuery({
    queryKey: ['ticket-categories'],
    queryFn: () => api<TicketCategory[]>('/tickets/categories', { auth: false }),
  })
  const refresh = () => queryClient.invalidateQueries({ queryKey: ['promo-codes'] })

  const save = useMutation({
    mutationFn: (values: CodeForm) => {
      const common = {
        label: values.label?.trim() || null,
        max_uses: values.max_uses,
        speakers_only: values.speakers_only,
        expires_on: values.expires_on?.format('YYYY-MM-DD') ?? null,
      }
      return editing && editing !== 'new'
        ? api<PromoCode>(`/admin/promo-codes/${editing.id}`, { method: 'PATCH', body: common })
        : api<PromoCode>('/admin/promo-codes', {
            method: 'POST',
            body: { ...common, code: values.code?.trim() || null, ticket_category_id: values.ticket_category_id },
          })
    },
    onSuccess: (promo) => {
      message.success(`Code ${promo.code} enregistré`)
      refresh()
      setEditing(null)
    },
    onError: (err) => message.error(err.message),
  })

  const toggle = useMutation({
    mutationFn: ({ id, is_active }: { id: number; is_active: boolean }) =>
      api<PromoCode>(`/admin/promo-codes/${id}`, { method: 'PATCH', body: { is_active } }),
    onSuccess: refresh,
    onError: (err) => message.error(err.message),
  })

  const open = (promo: PromoCode | 'new') => {
    form.resetFields()
    if (promo !== 'new') {
      form.setFieldsValue({
        code: promo.code,
        label: promo.label ?? '',
        ticket_category_id: promo.ticket_category_id,
        max_uses: promo.max_uses,
        speakers_only: promo.speakers_only,
        expires_on: promo.expires_on ? dayjs(promo.expires_on) : null,
      })
    }
    setEditing(promo)
  }

  const columns: TableColumnsType<PromoCode> = [
    {
      title: 'Code',
      dataIndex: 'code',
      render: (code: string, row) => (
        <>
          <Typography.Text strong copyable>
            {code}
          </Typography.Text>
          {row.label && (
            <div>
              <Typography.Text type="secondary">{row.label}</Typography.Text>
            </div>
          )}
        </>
      ),
    },
    { title: 'Billet offert', dataIndex: 'category_name', responsive: ['md'] },
    {
      title: 'Utilisé',
      key: 'uses',
      width: 110,
      render: (_, row) => <Tag color={row.uses >= row.max_uses ? 'red' : 'green'}>{`${row.uses} / ${row.max_uses}`}</Tag>,
    },
    {
      title: 'Pour',
      dataIndex: 'speakers_only',
      width: 170,
      responsive: ['md'],
      render: (only: boolean) => (only ? 'Speakers seulement' : 'Toute personne'),
    },
    {
      title: 'Expire le',
      dataIndex: 'expires_on',
      width: 120,
      responsive: ['lg'],
      render: (day: string | null) => (day ? dayjs(day).format('DD/MM/YYYY') : 'Jamais'),
    },
    {
      title: 'Actif',
      key: 'active',
      width: 80,
      render: (_, row) => (
        <Switch
          checked={row.is_active}
          loading={toggle.isPending && toggle.variables?.id === row.id}
          onChange={(is_active) => toggle.mutate({ id: row.id, is_active })}
          aria-label={`Activer le code ${row.code}`}
        />
      ),
    },
    {
      title: '',
      key: 'actions',
      width: 120,
      render: (_, row) => (
        <Button icon={<EditOutlined />} onClick={() => open(row)}>
          Modifier
        </Button>
      ),
    },
  ]

  return (
    <Card
      title="Codes d’invitation (100 % de réduction)"
      extra={
        <Button type="primary" icon={<PlusOutlined />} onClick={() => open('new')}>
          Générer un code
        </Button>
      }
    >
      {error && <Alert type="error" title={error.message} showIcon style={{ marginBottom: 16 }} />}
      <Typography.Paragraph type="secondary">
        Chaque code donne un billet gratuit, un seul par adresse email. Le speaker l’entre dans son espace personnel et
        reçoit son billet par email.
      </Typography.Paragraph>
      <Table<PromoCode>
        rowKey="id"
        columns={columns}
        dataSource={data}
        loading={isLoading}
        pagination={{ pageSize: 20, hideOnSinglePage: true }}
        locale={{ emptyText: 'Aucun code' }}
      />

      <Modal
        title={isNew ? 'Générer un code' : 'Modifier le code'}
        open={editing !== null}
        onCancel={() => setEditing(null)}
        okText="Enregistrer"
        cancelText="Annuler"
        confirmLoading={save.isPending}
        onOk={() => form.submit()}
        forceRender
      >
        <Form
          form={form}
          layout="vertical"
          initialValues={{ max_uses: 1, speakers_only: true, expires_on: null }}
          onFinish={(values) => save.mutate(values)}
        >
          <Form.Item name="code" label="Code" extra={isNew ? 'Vide : un code est généré automatiquement (conseillé).' : undefined}>
            <Input maxLength={40} disabled={!isNew} />
          </Form.Item>
          <Form.Item name="label" label="Note pour l’équipe">
            <Input maxLength={150} placeholder="Speakers 2027" />
          </Form.Item>
          <Form.Item
            name="ticket_category_id"
            label="Catégorie du billet offert"
            rules={[{ required: true, message: 'Catégorie obligatoire' }]}
            extra="Chaque billet offert prend une place dans cette catégorie."
          >
            <Select
              disabled={!isNew}
              loading={categories.isLoading}
              options={categories.data?.map((c) => ({ value: c.id, label: `${c.name} (${c.remaining_quota} places libres)` }))}
            />
          </Form.Item>
          <Form.Item
            name="max_uses"
            label="Nombre de billets"
            rules={[{ required: true, message: 'Nombre obligatoire' }]}
            extra="Un seul code pour tous les speakers : mettez le nombre de speakers."
          >
            <InputNumber min={1} max={10000} precision={0} style={{ width: '100%' }} />
          </Form.Item>
          <Form.Item
            name="speakers_only"
            label="Réservé aux speakers"
            valuePropName="checked"
            extra="Seules les adresses des speakers acceptés ou ajoutés par vous fonctionnent, même si le code circule."
          >
            <Switch />
          </Form.Item>
          <Form.Item name="expires_on" label="Dernier jour d’utilisation" extra="Vide : pas de date de fin.">
            <DatePicker format="DD/MM/YYYY" style={{ width: '100%' }} />
          </Form.Item>
        </Form>
      </Modal>
    </Card>
  )
}
