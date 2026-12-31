import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Alert,
  App,
  Button,
  Card,
  DatePicker,
  Flex,
  Form,
  Input,
  InputNumber,
  Modal,
  Popconfirm,
  Select,
  Space,
  Table,
  TimePicker,
  Typography,
} from 'antd'
import type { TableColumnsType } from 'antd'
import { EditOutlined, PlusOutlined } from '@ant-design/icons'
import dayjs from 'dayjs'
import type { Dayjs } from 'dayjs'

import { api } from '../../api/client'
import type { CFPSubmission, ProgramSession, Room, Speaker } from '../../api/types'
import { LEVEL_OPTIONS, useTopics } from '../../topics'

const DESCRIPTION_MAX = 1200

interface SessionForm {
  title: string
  description?: string
  room_id: number
  day: Dayjs
  hours: [Dayjs, Dayjs]
  topic?: string
  level?: string
  speaker_id?: number
}

interface RoomForm {
  name: string
  capacity: number
}

// Les horaires sont ceux d'Abidjan (UTC+0) : on lit et on écrit l'heure UTC telle quelle,
// quel que soit le fuseau de l'ordinateur.
const localTime = (iso: string) => dayjs(iso.slice(0, 16))
const toIso = (day: Dayjs, hour: Dayjs) => `${day.format('YYYY-MM-DD')}T${hour.format('HH:mm')}:00Z`

function RoomsModal({ rooms, open, onClose }: { rooms: Room[]; open: boolean; onClose: () => void }) {
  const { message } = App.useApp()
  const queryClient = useQueryClient()
  const [editing, setEditing] = useState<Room | null>(null)
  const [form] = Form.useForm<RoomForm>()

  const stopEditing = () => {
    setEditing(null)
    form.resetFields()
  }
  const onSuccess = () => {
    stopEditing()
    queryClient.invalidateQueries({ queryKey: ['rooms'] })
  }

  const save = useMutation({
    mutationFn: (values: RoomForm) =>
      editing
        ? api<Room>(`/program/rooms/${editing.id}`, { method: 'PUT', body: values })
        : api<Room>('/program/rooms', { method: 'POST', body: values }),
    onSuccess,
    onError: (err) => message.error(err.message),
  })
  const remove = useMutation({
    mutationFn: (id: number) => api<void>(`/program/rooms/${id}`, { method: 'DELETE' }),
    onSuccess,
    onError: (err) => message.error(err.message),
  })

  const columns: TableColumnsType<Room> = [
    { title: 'Nom', dataIndex: 'name' },
    { title: 'Places', dataIndex: 'capacity', width: 80 },
    {
      title: '',
      key: 'actions',
      width: 200,
      render: (_, room) => (
        <Space>
          <Button
            size="small"
            onClick={() => {
              setEditing(room)
              form.setFieldsValue({ name: room.name, capacity: room.capacity })
            }}
          >
            Modifier
          </Button>
          <Popconfirm title="Supprimer cette salle ?" okText="Supprimer" cancelText="Annuler" onConfirm={() => remove.mutate(room.id)}>
            <Button size="small" danger>
              Supprimer
            </Button>
          </Popconfirm>
        </Space>
      ),
    },
  ]

  return (
    <Modal title="Salles" open={open} onCancel={onClose} footer={null} forceRender>
      <Table<Room>
        rowKey="id"
        size="small"
        pagination={false}
        dataSource={rooms}
        columns={columns}
        locale={{ emptyText: 'Aucune salle' }}
      />
      <Form form={form} layout="vertical" style={{ marginTop: 24 }} onFinish={(values) => save.mutate(values)}>
        <Typography.Title level={5}>{editing ? `Modifier « ${editing.name} »` : 'Ajouter une salle'}</Typography.Title>
        <Form.Item name="name" label="Nom" rules={[{ required: true, whitespace: true, message: 'Nom obligatoire' }]}>
          <Input maxLength={120} />
        </Form.Item>
        <Form.Item name="capacity" label="Nombre de places" rules={[{ required: true, message: 'Nombre obligatoire' }]}>
          <InputNumber min={1} precision={0} style={{ width: '100%' }} />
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

export default function ProgramPage() {
  const { message } = App.useApp()
  const queryClient = useQueryClient()
  // null : fenêtre fermée ; 'new' : ajout ; sinon la session modifiée.
  const [editing, setEditing] = useState<ProgramSession | 'new' | null>(null)
  const [roomsOpen, setRoomsOpen] = useState(false)
  const [form] = Form.useForm<SessionForm>()
  const { topicOptions } = useTopics()

  const sessions = useQuery({ queryKey: ['program'], queryFn: () => api<ProgramSession[]>('/program', { auth: false }) })
  const rooms = useQuery({ queryKey: ['rooms'], queryFn: () => api<Room[]>('/program/rooms', { auth: false }) })
  const speakers = useQuery({ queryKey: ['admin-speakers'], queryFn: () => api<Speaker[]>('/admin/speakers') })
  const submissions = useQuery({
    queryKey: ['cfp-submissions'],
    queryFn: () => api<CFPSubmission[]>('/cfp/submissions'),
  })
  const error = sessions.error ?? rooms.error ?? speakers.error ?? submissions.error
  const refresh = () => queryClient.invalidateQueries({ queryKey: ['program'] })

  const planned = new Set(sessions.data?.map((s) => s.title))
  const accepted = submissions.data?.filter((s) => s.status === 'accepté' && !planned.has(s.title)) ?? []

  const save = useMutation({
    mutationFn: (values: SessionForm) => {
      const body = {
        title: values.title.trim(),
        description: values.description?.trim() || null,
        room_id: values.room_id,
        start_at: toIso(values.day, values.hours[0]),
        end_at: toIso(values.day, values.hours[1]),
        topic: values.topic || null,
        level: values.level || null,
        speaker_id: values.speaker_id ?? null,
      }
      return editing && editing !== 'new'
        ? api<ProgramSession>(`/program/sessions/${editing.id}`, { method: 'PUT', body })
        : api<ProgramSession>('/program/sessions', { method: 'POST', body })
    },
    onSuccess: (session) => {
      message.success(`« ${session.title} » enregistrée au programme`)
      refresh()
      setEditing(null)
    },
    onError: (err) => message.error(err.message),
  })

  const remove = useMutation({
    mutationFn: (id: number) => api<void>(`/program/sessions/${id}`, { method: 'DELETE' }),
    onSuccess: refresh,
    onError: (err) => message.error(err.message),
  })

  const open = (session: ProgramSession | 'new') => {
    form.resetFields()
    if (session !== 'new') {
      form.setFieldsValue({
        title: session.title,
        description: session.description ?? '',
        room_id: session.room_id,
        day: localTime(session.start_at),
        hours: [localTime(session.start_at), localTime(session.end_at)],
        topic: session.topic || undefined,
        level: session.level || undefined,
        speaker_id: session.speaker_id ?? undefined,
      })
    } else {
      // Même jour que la dernière session, pour enchaîner la saisie.
      const last = sessions.data?.[sessions.data.length - 1]
      if (last) form.setFieldsValue({ day: localTime(last.start_at) })
    }
    setEditing(session)
  }

  const fillFromSubmission = (id: number | undefined) => {
    const submission = accepted.find((s) => s.id === id)
    if (!submission) return
    const speaker = speakers.data?.find((s) => s.user_id === submission.speaker_id)
    form.setFieldsValue({
      title: submission.title,
      description: submission.description.slice(0, DESCRIPTION_MAX),
      topic: submission.topic,
      level: submission.level,
      speaker_id: speaker?.id,
    })
    if (!speaker) message.warning('Ce speaker n’est pas encore dans la page Speakers : importez d’abord les acceptés du CFP.')
    if (submission.description.length > DESCRIPTION_MAX) {
      message.warning(`Description raccourcie à ${DESCRIPTION_MAX} caractères : relisez-la.`)
    }
  }

  const roomName = (id: number) => rooms.data?.find((r) => r.id === id)?.name ?? '—'
  const speakerName = (id: number | null) => speakers.data?.find((s) => s.id === id)?.name ?? '—'

  const columns: TableColumnsType<ProgramSession> = [
    {
      title: 'Horaire',
      key: 'time',
      width: 160,
      render: (_, row) => (
        <>
          <Typography.Text strong>{localTime(row.start_at).format('ddd DD/MM/YYYY')}</Typography.Text>
          <div>
            {localTime(row.start_at).format('HH:mm')} – {localTime(row.end_at).format('HH:mm')}
          </div>
        </>
      ),
    },
    { title: 'Session', dataIndex: 'title' },
    { title: 'Speaker', key: 'speaker', responsive: ['md'], render: (_, row) => speakerName(row.speaker_id) },
    { title: 'Salle', key: 'room', width: 140, responsive: ['md'], render: (_, row) => roomName(row.room_id) },
    {
      title: '',
      key: 'actions',
      width: 230,
      render: (_, row) => (
        <Space wrap>
          <Button icon={<EditOutlined />} onClick={() => open(row)}>
            Modifier
          </Button>
          <Popconfirm title="Retirer du programme ?" okText="Retirer" cancelText="Annuler" onConfirm={() => remove.mutate(row.id)}>
            <Button danger>Retirer</Button>
          </Popconfirm>
        </Space>
      ),
    },
  ]

  return (
    <Card
      title="Programme"
      extra={
        <Space wrap>
          <Button onClick={() => setRoomsOpen(true)}>Salles</Button>
          <Button type="primary" icon={<PlusOutlined />} disabled={!rooms.data?.length} onClick={() => open('new')}>
            Ajouter une session
          </Button>
        </Space>
      }
    >
      {error && <Alert type="error" title={error.message} showIcon style={{ marginBottom: 16 }} />}
      {rooms.data?.length === 0 && (
        <Alert type="info" showIcon title="Commencez par ajouter une salle avec le bouton « Salles »." style={{ marginBottom: 16 }} />
      )}
      <Typography.Paragraph type="secondary">
        Heure d’Abidjan. Une session enregistrée est visible tout de suite dans le programme public.
      </Typography.Paragraph>
      <Table<ProgramSession>
        rowKey="id"
        columns={columns}
        dataSource={sessions.data}
        loading={sessions.isLoading}
        pagination={{ pageSize: 50, hideOnSinglePage: true }}
        locale={{ emptyText: 'Aucune session' }}
      />

      <RoomsModal rooms={rooms.data ?? []} open={roomsOpen} onClose={() => setRoomsOpen(false)} />

      <Modal
        title={editing === 'new' ? 'Ajouter une session' : 'Modifier la session'}
        open={editing !== null}
        onCancel={() => setEditing(null)}
        okText="Enregistrer"
        cancelText="Annuler"
        confirmLoading={save.isPending}
        onOk={() => form.submit()}
        forceRender
      >
        {editing === 'new' && accepted.length > 0 && (
          <Flex vertical gap={4} style={{ marginBottom: 16 }}>
            <Typography.Text>Remplir avec une proposition acceptée</Typography.Text>
            <Select<number>
              aria-label="Proposition acceptée"
              allowClear
              showSearch={{ optionFilterProp: 'label' }}
              placeholder="Choisir (facultatif)"
              onChange={fillFromSubmission}
              options={accepted.map((s) => ({ value: s.id, label: `${s.title} — ${s.speaker?.full_name ?? s.speaker?.email ?? ''}` }))}
            />
          </Flex>
        )}
        <Form form={form} layout="vertical" onFinish={(values) => save.mutate(values)}>
          <Form.Item name="title" label="Titre" rules={[{ required: true, whitespace: true, message: 'Titre obligatoire' }]}>
            <Input maxLength={255} />
          </Form.Item>
          <Form.Item name="speaker_id" label="Speaker" extra="Vide pour une pause ou un moment sans speaker.">
            <Select
              allowClear
              showSearch={{ optionFilterProp: 'label' }}
              options={speakers.data?.map((s) => ({ value: s.id, label: s.is_published ? s.name : `${s.name} (masqué du site)` }))}
            />
          </Form.Item>
          <Form.Item name="room_id" label="Salle" rules={[{ required: true, message: 'Salle obligatoire' }]}>
            <Select options={rooms.data?.map((r) => ({ value: r.id, label: r.name }))} />
          </Form.Item>
          <Form.Item name="day" label="Jour" rules={[{ required: true, message: 'Jour obligatoire' }]}>
            <DatePicker format="DD/MM/YYYY" style={{ width: '100%' }} />
          </Form.Item>
          <Form.Item name="hours" label="Début et fin" rules={[{ required: true, message: 'Horaires obligatoires' }]}>
            <TimePicker.RangePicker format="HH:mm" minuteStep={5} style={{ width: '100%' }} />
          </Form.Item>
          <Form.Item name="description" label="Description">
            <Input.TextArea autoSize={{ minRows: 3, maxRows: 10 }} maxLength={DESCRIPTION_MAX} showCount />
          </Form.Item>
          <Form.Item name="topic" label="Thématique">
            <Select allowClear options={topicOptions} />
          </Form.Item>
          <Form.Item name="level" label="Niveau">
            <Select allowClear options={LEVEL_OPTIONS} />
          </Form.Item>
        </Form>
      </Modal>
    </Card>
  )
}
