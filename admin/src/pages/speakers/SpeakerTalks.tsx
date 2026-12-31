import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { App, Button, Flex, Form, Input, Select, Space, Tag, Typography } from 'antd'
import { PlusOutlined } from '@ant-design/icons'

import { api } from '../../api/client'
import type { CFPSubmission, Speaker, SubmissionFormat } from '../../api/types'
import { LEVEL_OPTIONS, useTopics } from '../../topics'
import { FORMAT_LABELS } from '../cfp/status'

interface TalkForm {
  title: string
  description: string
  topic: string
  level: string
  format: SubmissionFormat
}

const FORMAT_OPTIONS = Object.entries(FORMAT_LABELS).map(([value, label]) => ({ value, label }))

// Sujets du speaker. Un sujet ajouté ici devient une proposition déjà acceptée.
export default function SpeakerTalks({ speaker }: { speaker: Speaker }) {
  const { message } = App.useApp()
  const queryClient = useQueryClient()
  const { topicOptions, topicLabel } = useTopics()
  const [adding, setAdding] = useState(false)
  const [form] = Form.useForm<TalkForm>()

  const add = useMutation({
    mutationFn: (values: TalkForm) =>
      api<CFPSubmission>(`/admin/speakers/${speaker.id}/talks`, { method: 'POST', body: values }),
    onSuccess: (talk) => {
      message.success(`Sujet « ${talk.title} » ajouté, déjà accepté`)
      setAdding(false)
      return Promise.all(
        ['admin-speakers', 'cfp-submissions'].map((key) => queryClient.invalidateQueries({ queryKey: [key] })),
      )
    },
    onError: (err) => message.error(err.message),
  })

  return (
    <div>
      <Typography.Text strong>Sujets</Typography.Text>
      {speaker.talks.map((talk, index) => (
        <div key={index}>
          {talk.title} {talk.topic && <Tag>{topicLabel(talk.topic)}</Tag>}
        </div>
      ))}
      {speaker.talks.length === 0 && (
        <div>
          <Typography.Text type="secondary">Aucun sujet accepté pour le moment.</Typography.Text>
        </div>
      )}
      {adding ? (
        <Form form={form} layout="vertical" style={{ marginTop: 12 }} preserve={false} onFinish={(values) => add.mutate(values)}>
          <Form.Item name="title" label="Titre" rules={[{ required: true, whitespace: true, message: 'Titre obligatoire' }]}>
            <Input maxLength={255} />
          </Form.Item>
          <Form.Item
            name="description"
            label="Description du sujet"
            rules={[{ required: true, whitespace: true, message: 'Description obligatoire' }]}
          >
            <Input.TextArea autoSize={{ minRows: 3, maxRows: 10 }} maxLength={5000} />
          </Form.Item>
          <Form.Item name="topic" label="Thématique" rules={[{ required: true, message: 'Thématique obligatoire' }]}>
            <Select options={topicOptions} />
          </Form.Item>
          <Flex gap={16}>
            <Form.Item name="level" label="Niveau" rules={[{ required: true, message: 'Niveau obligatoire' }]} style={{ flex: 1 }}>
              <Select options={LEVEL_OPTIONS} />
            </Form.Item>
            <Form.Item name="format" label="Format" rules={[{ required: true, message: 'Format obligatoire' }]} style={{ flex: 1 }}>
              <Select options={FORMAT_OPTIONS} />
            </Form.Item>
          </Flex>
          <Space>
            <Button type="primary" htmlType="submit" loading={add.isPending}>
              Ajouter ce sujet
            </Button>
            <Button onClick={() => setAdding(false)}>Annuler</Button>
          </Space>
        </Form>
      ) : (
        <Button icon={<PlusOutlined />} style={{ marginTop: 8 }} disabled={!speaker.email} onClick={() => setAdding(true)}>
          Ajouter un sujet
        </Button>
      )}
      {!speaker.email && (
        <div>
          <Typography.Text type="secondary">Enregistrez d’abord son adresse email.</Typography.Text>
        </div>
      )}
    </div>
  )
}
