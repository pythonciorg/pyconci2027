import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { App, Button, Form, Input, Modal, Popconfirm, Space, Table, Typography } from 'antd'
import type { TableColumnsType } from 'antd'

import { api } from '../../api/client'
import type { Topic } from '../../api/types'
import { useTopics } from '../../topics'

interface TopicForm {
  name: string
  name_en?: string
}

export default function TopicsModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { message } = App.useApp()
  const queryClient = useQueryClient()
  const { topics } = useTopics()
  const [editing, setEditing] = useState<Topic | null>(null)
  const [form] = Form.useForm<TopicForm>()

  const stopEditing = () => {
    setEditing(null)
    form.resetFields()
  }
  const refresh = () => queryClient.invalidateQueries({ queryKey: ['topics'] })

  const save = useMutation({
    mutationFn: (values: TopicForm) => {
      const body = { name: values.name.trim(), name_en: values.name_en?.trim() || null }
      return editing
        ? api<Topic>(`/topics/${editing.id}`, { method: 'PUT', body })
        : api<Topic>('/topics', { method: 'POST', body })
    },
    onSuccess: (topic) => {
      message.success(`Thématique « ${topic.name} » enregistrée`)
      stopEditing()
      refresh()
    },
    onError: (err) => message.error(err.message),
  })
  const remove = useMutation({
    mutationFn: (id: number) => api<void>(`/topics/${id}`, { method: 'DELETE' }),
    onSuccess: () => {
      stopEditing()
      refresh()
    },
    onError: (err) => message.error(err.message),
  })

  const columns: TableColumnsType<Topic> = [
    { title: 'Nom', dataIndex: 'name' },
    {
      title: '',
      key: 'actions',
      width: 200,
      render: (_, topic) => (
        <Space>
          <Button
            size="small"
            onClick={() => {
              setEditing(topic)
              form.setFieldsValue({ name: topic.name, name_en: topic.name_en ?? '' })
            }}
          >
            Modifier
          </Button>
          <Popconfirm
            title="Supprimer cette thématique ?"
            okText="Supprimer"
            cancelText="Annuler"
            onConfirm={() => remove.mutate(topic.id)}
          >
            <Button size="small" danger>
              Supprimer
            </Button>
          </Popconfirm>
        </Space>
      ),
    },
  ]

  return (
    <Modal title="Thématiques" open={open} onCancel={onClose} footer={null} forceRender>
      <Table<Topic>
        rowKey="id"
        size="small"
        pagination={false}
        dataSource={topics}
        columns={columns}
        locale={{ emptyText: 'Aucune thématique' }}
      />
      <Form form={form} layout="vertical" style={{ marginTop: 24 }} onFinish={(values) => save.mutate(values)}>
        <Typography.Title level={5}>{editing ? `Modifier « ${editing.name} »` : 'Ajouter une thématique'}</Typography.Title>
        <Form.Item name="name" label="Nom" rules={[{ required: true, whitespace: true, message: 'Nom obligatoire' }]}>
          <Input maxLength={100} />
        </Form.Item>
        <Form.Item name="name_en" label="Nom en anglais (facultatif)">
          <Input maxLength={100} />
        </Form.Item>
        <Space>
          <Button type="primary" htmlType="submit" loading={save.isPending}>
            {editing ? 'Enregistrer' : 'Ajouter'}
          </Button>
          {editing && <Button onClick={stopEditing}>Annuler</Button>}
        </Space>
      </Form>
    </Modal>
  )
}
