import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  App,
  Alert,
  Button,
  Card,
  Descriptions,
  Drawer,
  Flex,
  Input,
  Popconfirm,
  Segmented,
  Table,
  Tag,
  Typography,
} from 'antd'
import type { TableColumnsType } from 'antd'
import dayjs from 'dayjs'

import { api } from '../../api/client'
import type { CFPSubmission, SubmissionStatus } from '../../api/types'
import { FORMAT_LABELS, STATUSES, STATUS_META } from './status'

type Filter = SubmissionStatus | 'tous'

// Note interne des reviewers. Elle s'enregistre seule : le statut ne change pas et le speaker n'est pas prévenu.
// Le composant est recréé (key) à chaque proposition ouverte, ce qui remet le brouillon à zéro.
function ReviewNote({ submission }: { submission: CFPSubmission }) {
  const { message } = App.useApp()
  const queryClient = useQueryClient()
  const saved = submission.review_comment ?? ''
  const [comment, setComment] = useState(saved)

  const saveComment = useMutation({
    mutationFn: (review_comment: string) =>
      api<CFPSubmission>(`/cfp/submissions/${submission.id}/status`, { method: 'PATCH', body: { review_comment } }),
    onSuccess: () => {
      message.success('Note enregistrée')
      queryClient.invalidateQueries({ queryKey: ['cfp-submissions'] })
    },
    onError: (err) => message.error(err.message),
  })

  return (
    <div>
      <Typography.Title level={5}>Note interne</Typography.Title>
      <Typography.Paragraph type="secondary">Visible uniquement par l'équipe, jamais par le speaker.</Typography.Paragraph>
      <Input.TextArea
        value={comment}
        onChange={(e) => setComment(e.target.value)}
        autoSize={{ minRows: 3, maxRows: 10 }}
        maxLength={5000}
        placeholder="Avis, points à vérifier, décision du comité…"
      />
      <Button
        style={{ marginTop: 8 }}
        disabled={comment === saved}
        loading={saveComment.isPending}
        onClick={() => saveComment.mutate(comment)}
      >
        Enregistrer la note
      </Button>
    </div>
  )
}

export default function CfpPage() {
  const { message } = App.useApp()
  const queryClient = useQueryClient()
  const [filter, setFilter] = useState<Filter>('tous')
  const [search, setSearch] = useState('')
  const [selectedId, setSelectedId] = useState<number | null>(null)

  // Toutes les propositions : le filtre et la recherche se font dans le navigateur,
  // ce qui permet d'afficher le nombre de propositions par statut.
  const { data = [], isLoading, error } = useQuery({
    queryKey: ['cfp-submissions'],
    queryFn: () => api<CFPSubmission[]>('/cfp/submissions'),
  })

  const updateStatus = useMutation({
    mutationFn: ({ id, status }: { id: number; status: SubmissionStatus }) =>
      api<CFPSubmission>(`/cfp/submissions/${id}/status`, { method: 'PATCH', body: { status } }),
    onSuccess: (updated) => {
      message.success(`Statut passé à « ${STATUS_META[updated.status].label} ». Le speaker est prévenu par email.`)
      queryClient.invalidateQueries({ queryKey: ['cfp-submissions'] })
    },
    onError: (err) => message.error(err.message),
  })


  const counts = useMemo(() => {
    const result: Record<Filter, number> = { tous: data.length, soumis: 0, en_revue: 0, accepté: 0, refusé: 0 }
    for (const submission of data) result[submission.status] += 1
    return result
  }, [data])

  const rows = useMemo(() => {
    const term = search.trim().toLowerCase()
    return data
      .filter((s) => filter === 'tous' || s.status === filter)
      .filter(
        (s) =>
          !term ||
          `${s.title} ${s.topic} ${s.speaker?.full_name ?? ''} ${s.speaker?.email ?? ''}`.toLowerCase().includes(term),
      )
      .sort((a, b) => b.created_at.localeCompare(a.created_at))
  }, [data, filter, search])

  const selected = data.find((s) => s.id === selectedId) ?? null

  const columns: TableColumnsType<CFPSubmission> = [
    {
      title: 'Titre',
      dataIndex: 'title',
      render: (title: string, row) => (
        <Typography.Link onClick={() => setSelectedId(row.id)}>{title}</Typography.Link>
      ),
    },
    {
      title: 'Speaker',
      key: 'speaker',
      responsive: ['md'],
      render: (_, row) => row.speaker?.full_name || row.speaker?.email || '—',
    },
    { title: 'Format', dataIndex: 'format', width: 100, render: (f: CFPSubmission['format']) => FORMAT_LABELS[f] },
    { title: 'Thème', dataIndex: 'topic', responsive: ['lg'] },
    { title: 'Niveau', dataIndex: 'level', width: 130, responsive: ['lg'] },
    {
      title: 'Statut',
      dataIndex: 'status',
      width: 110,
      render: (status: SubmissionStatus) => <Tag color={STATUS_META[status].color}>{STATUS_META[status].label}</Tag>,
    },
    {
      title: 'Soumise le',
      dataIndex: 'created_at',
      width: 130,
      responsive: ['sm'],
      render: (date: string) => dayjs(date).format('DD/MM/YYYY'),
    },
  ]

  return (
    <Card title="Propositions CFP">
      {error && <Alert type="error" title={error.message} showIcon style={{ marginBottom: 16 }} />}

      <Flex wrap gap={12} justify="space-between" style={{ marginBottom: 16 }}>
        <Segmented<Filter>
          value={filter}
          onChange={setFilter}
          options={[
            { value: 'tous', label: `Toutes (${counts.tous})` },
            ...STATUSES.map((s) => ({ value: s, label: `${STATUS_META[s].label} (${counts[s]})` })),
          ]}
        />
        <Input.Search
          placeholder="Titre, thème ou speaker"
          allowClear
          onChange={(e) => setSearch(e.target.value)}
          style={{ maxWidth: 320 }}
        />
      </Flex>

      <Table<CFPSubmission>
        rowKey="id"
        columns={columns}
        dataSource={rows}
        loading={isLoading}
        pagination={{ pageSize: 10, hideOnSinglePage: true }}
        onRow={(row) => ({ onClick: () => setSelectedId(row.id), style: { cursor: 'pointer' } })}
        locale={{ emptyText: 'Aucune proposition' }}
      />

      <Drawer
        title={selected?.title}
        open={selected !== null}
        onClose={() => setSelectedId(null)}
        size={560}
        extra={selected && <Tag color={STATUS_META[selected.status].color}>{STATUS_META[selected.status].label}</Tag>}
      >
        {selected && (
          <Flex vertical gap={24}>
            <Descriptions column={1} size="small" bordered>
              <Descriptions.Item label="Format">{FORMAT_LABELS[selected.format]}</Descriptions.Item>
              <Descriptions.Item label="Thème">{selected.topic}</Descriptions.Item>
              <Descriptions.Item label="Niveau">{selected.level}</Descriptions.Item>
              <Descriptions.Item label="Speaker">
                {selected.speaker ? (
                  <>
                    {selected.speaker.full_name && <div>{selected.speaker.full_name}</div>}
                    <Typography.Link href={`mailto:${selected.speaker.email}`}>{selected.speaker.email}</Typography.Link>
                  </>
                ) : (
                  `Compte n° ${selected.speaker_id}`
                )}
              </Descriptions.Item>
              <Descriptions.Item label="Soumise le">{dayjs(selected.created_at).format('DD/MM/YYYY à HH:mm')}</Descriptions.Item>
            </Descriptions>

            <div>
              <Typography.Title level={5}>Description</Typography.Title>
              <Typography.Paragraph style={{ whiteSpace: 'pre-wrap' }}>{selected.description}</Typography.Paragraph>
            </div>

            <ReviewNote key={selected.id} submission={selected} />

            <div>
              <Typography.Title level={5}>Changer le statut</Typography.Title>
              <Flex wrap gap={8}>
                {STATUSES.filter((s) => s !== selected.status).map((status) => (
                  <Popconfirm
                    key={status}
                    title={`Passer en « ${STATUS_META[status].label} » ?`}
                    description="Le speaker recevra un email."
                    okText="Confirmer"
                    cancelText="Annuler"
                    onConfirm={() => updateStatus.mutateAsync({ id: selected.id, status })}
                  >
                    <Button
                      type={status === 'accepté' ? 'primary' : 'default'}
                      danger={status === 'refusé'}
                      loading={updateStatus.isPending && updateStatus.variables?.status === status}
                    >
                      {STATUS_META[status].label}
                    </Button>
                  </Popconfirm>
                ))}
              </Flex>
            </div>
          </Flex>
        )}
      </Drawer>
    </Card>
  )
}
