import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Alert,
  App,
  Avatar,
  Button,
  Card,
  Flex,
  Form,
  Input,
  Modal,
  Popconfirm,
  Space,
  Switch,
  Table,
  Tag,
  Typography,
  Upload,
} from 'antd'
import type { TableColumnsType } from 'antd'
import { DownloadOutlined, EditOutlined, ImportOutlined, PlusOutlined, UploadOutlined, UserOutlined } from '@ant-design/icons'

import { api } from '../../api/client'
import type { Speaker } from '../../api/types'
import { useAuth } from '../../auth/AuthContext'
import { saveBlob, shrinkPhoto } from '../../files'
import SpeakerTalks from './SpeakerTalks'

interface SpeakerForm {
  name: string
  email?: string
  bio?: string
  social_links?: string
  is_published: boolean
}

export default function SpeakersPage() {
  const { message } = App.useApp()
  const queryClient = useQueryClient()
  const { user } = useAuth()
  const isAdmin = user?.role === 'admin'
  // null : fenêtre fermée ; 'new' : ajout ; sinon le speaker modifié.
  const [editingId, setEditingId] = useState<number | 'new' | null>(null)
  const [search, setSearch] = useState('')
  const [form] = Form.useForm<SpeakerForm>()

  const { data = [], isLoading, error } = useQuery({
    queryKey: ['admin-speakers'],
    queryFn: () => api<Speaker[]>('/admin/speakers'),
  })
  const refresh = () => queryClient.invalidateQueries({ queryKey: ['admin-speakers'] })
  const editing = data.find((speaker) => speaker.id === editingId) ?? null

  const save = useMutation({
    mutationFn: (values: SpeakerForm) => {
      const body = {
        name: values.name.trim(),
        email: values.email?.trim() || null,
        bio: values.bio?.trim() || null,
        social_links: values.social_links?.trim() || null,
        is_published: values.is_published,
      }
      return editing
        ? api<Speaker>(`/speakers/${editing.id}`, { method: 'PUT', body })
        : api<Speaker>('/speakers/', { method: 'POST', body })
    },
    onSuccess: async (speaker) => {
      message.success(`Speaker « ${speaker.name} » enregistré`)
      await refresh()
      // Après un ajout, la fenêtre reste ouverte pour déposer la photo et la présentation.
      setEditingId(editing ? null : speaker.id)
    },
    onError: (err) => message.error(err.message),
  })

  const publish = useMutation({
    mutationFn: ({ id, is_published }: { id: number; is_published: boolean }) =>
      api<Speaker>(`/speakers/${id}`, { method: 'PUT', body: { is_published } }),
    onSuccess: refresh,
    onError: (err) => message.error(err.message),
  })

  const remove = useMutation({
    mutationFn: (id: number) => api<void>(`/speakers/${id}`, { method: 'DELETE' }),
    onSuccess: () => {
      message.success('Speaker supprimé')
      setEditingId(null)
      refresh()
    },
    onError: (err) => message.error(err.message),
  })

  const importAccepted = useMutation({
    mutationFn: () => api<{ created: number }>('/admin/speakers/import-accepted', { method: 'POST' }),
    onSuccess: ({ created }) => {
      message.success(created ? `${created} speaker(s) ajouté(s), masqués du site` : 'Tous les speakers acceptés sont déjà là')
      refresh()
    },
    onError: (err) => message.error(err.message),
  })

  const upload = useMutation({
    mutationFn: async ({ id, kind, file }: { id: number; kind: 'photo' | 'presentation'; file: File }) => {
      const body = new FormData()
      if (kind === 'photo') body.append('file', await shrinkPhoto(file), 'photo.jpg')
      else body.append('file', file, file.name)
      return api<Speaker>(`/admin/speakers/${id}/${kind}`, { method: 'POST', body })
    },
    onSuccess: (_, { kind }) => {
      message.success(kind === 'photo' ? 'Photo enregistrée' : 'Présentation enregistrée')
      refresh()
    },
    onError: (err) => message.error(err.message),
  })

  const download = useMutation({
    mutationFn: (speaker: Speaker) => api<Blob>(`/admin/speakers/${speaker.id}/presentation`, { responseType: 'blob' }),
    onSuccess: (blob, speaker) => saveBlob(blob, speaker.presentation_name ?? 'presentation'),
    onError: (err) => message.error(err.message),
  })

  const open = (speaker: Speaker | 'new') => {
    form.resetFields()
    if (speaker !== 'new') {
      form.setFieldsValue({
        name: speaker.name,
        email: speaker.email ?? '',
        bio: speaker.bio ?? '',
        social_links: speaker.social_links ?? '',
        is_published: speaker.is_published,
      })
    }
    setEditingId(speaker === 'new' ? 'new' : speaker.id)
  }

  const presentation = (row: Speaker) =>
    row.presentation_name || row.presentation_url ? (
      <Space wrap>
        {row.presentation_name && (
          <Button size="small" icon={<DownloadOutlined />} title={row.presentation_name} onClick={() => download.mutate(row)}>
            Fichier
          </Button>
        )}
        {row.presentation_url && (
          <Typography.Link href={row.presentation_url} target="_blank" rel="noopener noreferrer">
            Lien
          </Typography.Link>
        )}
      </Space>
    ) : (
      <Tag>Manquante</Tag>
    )

  const columns: TableColumnsType<Speaker> = [
    {
      title: 'Speaker',
      key: 'name',
      render: (_, row) => (
        <Flex gap={12} align="center">
          <Avatar size={44} src={row.photo_url ?? undefined} icon={<UserOutlined />} alt="" />
          <div>
            <Typography.Text strong>{row.name}</Typography.Text>
            <div>
              <Typography.Text type="secondary">{row.email ?? 'Pas d’email'}</Typography.Text>
            </div>
          </div>
        </Flex>
      ),
    },
    {
      title: 'Photo',
      key: 'photo',
      width: 110,
      responsive: ['md'],
      render: (_, row) => (row.photo_url ? <Tag color="green">Reçue</Tag> : <Tag>Manquante</Tag>),
    },
    { title: 'Présentation', key: 'presentation', width: 170, responsive: ['md'], render: (_, row) => presentation(row) },
    {
      title: 'Sur le site',
      key: 'published',
      width: 110,
      render: (_, row) => (
        <Switch
          checked={row.is_published}
          disabled={!isAdmin}
          loading={publish.isPending && publish.variables?.id === row.id}
          onChange={(is_published) => publish.mutate({ id: row.id, is_published })}
          aria-label={`Afficher ${row.name} sur le site`}
        />
      ),
    },
    {
      title: '',
      key: 'actions',
      width: 120,
      hidden: !isAdmin,
      render: (_, row) => (
        <Button icon={<EditOutlined />} onClick={() => open(row)}>
          Modifier
        </Button>
      ),
    },
  ]

  const term = search.trim().toLowerCase()
  const rows = data.filter((s) => `${s.name} ${s.email ?? ''}`.toLowerCase().includes(term))

  return (
    <Card
      title="Speakers"
      extra={
        isAdmin && (
          <Space wrap>
            <Button icon={<ImportOutlined />} loading={importAccepted.isPending} onClick={() => importAccepted.mutate()}>
              Importer les acceptés du CFP
            </Button>
            <Button type="primary" icon={<PlusOutlined />} onClick={() => open('new')}>
              Ajouter un speaker
            </Button>
          </Space>
        )
      }
    >
      {error && <Alert type="error" title={error.message} showIcon style={{ marginBottom: 16 }} />}
      <Input.Search
        placeholder="Nom ou email"
        allowClear
        onChange={(e) => setSearch(e.target.value)}
        style={{ maxWidth: 320, marginBottom: 16 }}
      />
      <Table<Speaker>
        rowKey="id"
        columns={columns}
        dataSource={rows}
        loading={isLoading}
        pagination={{ pageSize: 20, hideOnSinglePage: true }}
        locale={{ emptyText: 'Aucun speaker' }}
      />

      <Modal
        title={editing ? `Modifier « ${editing.name} »` : 'Ajouter un speaker'}
        open={editingId !== null}
        onCancel={() => setEditingId(null)}
        okText="Enregistrer"
        cancelText="Fermer"
        confirmLoading={save.isPending}
        onOk={() => form.submit()}
        forceRender
      >
        <Form
          form={form}
          layout="vertical"
          initialValues={{ is_published: true }}
          onFinish={(values) => save.mutate(values)}
        >
          <Form.Item name="name" label="Nom" rules={[{ required: true, whitespace: true, message: 'Nom obligatoire' }]}>
            <Input maxLength={255} />
          </Form.Item>
          <Form.Item
            name="email"
            label="Email"
            rules={[{ type: 'email', message: 'Adresse invalide' }]}
            extra="Jamais affiché sur le site. Nécessaire pour lui écrire et pour son billet gratuit."
          >
            <Input />
          </Form.Item>
          <Form.Item name="bio" label="Description (biographie)" extra="Affichée sur sa page de présentation.">
            <Input.TextArea autoSize={{ minRows: 3, maxRows: 10 }} maxLength={5000} />
          </Form.Item>
          <Form.Item name="social_links" label="Réseaux et site web" extra="Un lien par ligne : LinkedIn, GitHub, X…">
            <Input.TextArea autoSize={{ minRows: 1, maxRows: 4 }} maxLength={2000} />
          </Form.Item>
          <Form.Item name="is_published" label="Afficher sur le site" valuePropName="checked">
            <Switch />
          </Form.Item>
        </Form>

        {editing ? (
          <Flex vertical gap={16}>
            <Flex gap={16} align="center" wrap>
              <Avatar size={72} shape="square" src={editing.photo_url ?? undefined} icon={<UserOutlined />} alt="" />
              <Upload
                accept="image/jpeg,image/png,image/webp"
                showUploadList={false}
                beforeUpload={(file) => {
                  upload.mutate({ id: editing.id, kind: 'photo', file })
                  return false
                }}
              >
                <Button icon={<UploadOutlined />} loading={upload.isPending && upload.variables?.kind === 'photo'}>
                  Déposer la photo
                </Button>
              </Upload>
              <Upload
                accept=".pdf,.pptx,.ppt,.odp"
                showUploadList={false}
                beforeUpload={(file) => {
                  upload.mutate({ id: editing.id, kind: 'presentation', file })
                  return false
                }}
              >
                <Button icon={<UploadOutlined />} loading={upload.isPending && upload.variables?.kind === 'presentation'}>
                  Déposer la présentation
                </Button>
              </Upload>
            </Flex>
            <SpeakerTalks key={editing.id} speaker={editing} />
            {editing.presentation_name && <Typography.Text>Fichier reçu : {editing.presentation_name}</Typography.Text>}
            <div>
              <Typography.Text strong>Lien personnel du speaker</Typography.Text>
              <Typography.Paragraph copyable={{ text: editing.link }} style={{ marginBottom: 0, wordBreak: 'break-all' }}>
                {editing.link}
              </Typography.Paragraph>
              <Typography.Text type="secondary">
                Avec ce lien, il dépose lui-même sa photo et sa présentation. Ne le donnez qu’à lui.
              </Typography.Text>
            </div>
            <Popconfirm
              title="Supprimer ce speaker ?"
              description="Sa photo et sa présentation seront supprimées aussi."
              okText="Supprimer"
              cancelText="Annuler"
              okButtonProps={{ danger: true }}
              onConfirm={() => remove.mutate(editing.id)}
            >
              <Button danger style={{ alignSelf: 'flex-start' }}>
                Supprimer
              </Button>
            </Popconfirm>
          </Flex>
        ) : (
          <Typography.Text type="secondary">
            Enregistrez d’abord : vous pourrez ensuite déposer sa photo, sa présentation et ajouter son sujet.
          </Typography.Text>
        )}
      </Modal>
    </Card>
  )
}
