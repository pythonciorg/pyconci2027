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
  Segmented,
  Table,
  Tag,
  Typography,
} from 'antd'
import type { TableColumnsType } from 'antd'

import { api } from '../../api/client'
import type { ConductReport, ReportStatus } from '../../api/types'
import { formatDateTime } from '../../format'
import { REPORTS_QUERY_KEY, REPORT_STATUSES, REPORT_STATUS_META } from './status'

type Filter = ReportStatus | 'tous'

// Note de suivi. Recréée (key) à chaque signalement ouvert, ce qui remet le brouillon à zéro.
function FollowUpNote({ report }: { report: ConductReport }) {
  const { message } = App.useApp()
  const queryClient = useQueryClient()
  const saved = report.internal_note ?? ''
  const [note, setNote] = useState(saved)

  const saveNote = useMutation({
    mutationFn: (internal_note: string) =>
      api<ConductReport>(`/conduct-reports/${report.id}`, { method: 'PUT', body: { internal_note } }),
    onSuccess: () => {
      message.success('Note enregistrée')
      queryClient.invalidateQueries({ queryKey: REPORTS_QUERY_KEY })
    },
    onError: (err) => message.error(err.message),
  })

  return (
    <div>
      <Typography.Title level={5}>Suivi</Typography.Title>
      <Typography.Paragraph type="secondary">
        Personnes contactées, mesures prises, décision. Visible uniquement par les admins.
      </Typography.Paragraph>
      <Input.TextArea
        value={note}
        onChange={(e) => setNote(e.target.value)}
        autoSize={{ minRows: 3, maxRows: 12 }}
        maxLength={5000}
      />
      <Button
        style={{ marginTop: 8 }}
        disabled={note === saved}
        loading={saveNote.isPending}
        onClick={() => saveNote.mutate(note)}
      >
        Enregistrer la note
      </Button>
    </div>
  )
}

export default function ReportsPage() {
  const { message } = App.useApp()
  const queryClient = useQueryClient()
  const [filter, setFilter] = useState<Filter>('tous')
  const [selectedId, setSelectedId] = useState<number | null>(null)

  const { data = [], isLoading, error } = useQuery({
    queryKey: REPORTS_QUERY_KEY,
    queryFn: () => api<ConductReport[]>('/conduct-reports/'),
  })

  const updateStatus = useMutation({
    mutationFn: ({ id, status }: { id: number; status: ReportStatus }) =>
      api<ConductReport>(`/conduct-reports/${id}`, { method: 'PUT', body: { status } }),
    onSuccess: (updated) => {
      message.success(`Signalement passé à « ${REPORT_STATUS_META[updated.status].label} »`)
      queryClient.invalidateQueries({ queryKey: REPORTS_QUERY_KEY })
    },
    onError: (err) => message.error(err.message),
  })

  const counts = useMemo(() => {
    const result: Record<Filter, number> = { tous: data.length, new: 0, in_review: 0, resolved: 0, dismissed: 0 }
    for (const report of data) result[report.status] += 1
    return result
  }, [data])

  const rows = data.filter((r) => filter === 'tous' || r.status === filter)
  const selected = data.find((r) => r.id === selectedId) ?? null

  const columns: TableColumnsType<ConductReport> = [
    { title: 'N°', dataIndex: 'id', width: 70 },
    {
      title: 'Signalement',
      dataIndex: 'description',
      ellipsis: true,
      render: (description: string, row) => (
        <Typography.Link onClick={() => setSelectedId(row.id)}>{description}</Typography.Link>
      ),
    },
    { title: 'Lieu', dataIndex: 'incident_location', width: 160, responsive: ['md'], render: (v) => v ?? '—' },
    {
      title: 'Statut',
      dataIndex: 'status',
      width: 150,
      render: (status: ReportStatus) => (
        <Tag color={REPORT_STATUS_META[status].color}>{REPORT_STATUS_META[status].label}</Tag>
      ),
    },
    { title: 'Reçu le', dataIndex: 'created_at', width: 150, responsive: ['sm'], render: formatDateTime },
  ]

  return (
    <Card title="Signalements (code de conduite)">
      <Alert
        type="info"
        showIcon
        style={{ marginBottom: 16 }}
        title="Informations confidentielles"
        description="Les signalements peuvent être anonymes. Ne les recopiez pas hors du back-office et ne contactez la personne que si elle a laissé un email."
      />
      {error && <Alert type="error" title={error.message} showIcon style={{ marginBottom: 16 }} />}

      <Segmented<Filter>
        value={filter}
        onChange={setFilter}
        style={{ marginBottom: 16 }}
        options={[
          { value: 'tous', label: `Tous (${counts.tous})` },
          ...REPORT_STATUSES.map((s) => ({ value: s, label: `${REPORT_STATUS_META[s].label} (${counts[s]})` })),
        ]}
      />

      <Table<ConductReport>
        rowKey="id"
        columns={columns}
        dataSource={rows}
        loading={isLoading}
        pagination={{ pageSize: 20, hideOnSinglePage: true }}
        onRow={(row) => ({ onClick: () => setSelectedId(row.id), style: { cursor: 'pointer' } })}
        locale={{ emptyText: 'Aucun signalement' }}
      />

      <Drawer
        title={selected && `Signalement n° ${selected.id}`}
        open={selected !== null}
        onClose={() => setSelectedId(null)}
        size={560}
        extra={
          selected && (
            <Tag color={REPORT_STATUS_META[selected.status].color}>{REPORT_STATUS_META[selected.status].label}</Tag>
          )
        }
      >
        {selected && (
          <Flex vertical gap={24}>
            <Descriptions column={1} size="small" bordered>
              <Descriptions.Item label="Reçu le">{formatDateTime(selected.created_at)}</Descriptions.Item>
              <Descriptions.Item label="Lieu">{selected.incident_location ?? 'Non précisé'}</Descriptions.Item>
              <Descriptions.Item label="Contact">
                {selected.contact_email ? (
                  <Typography.Link href={`mailto:${selected.contact_email}`}>{selected.contact_email}</Typography.Link>
                ) : (
                  'Anonyme'
                )}
              </Descriptions.Item>
            </Descriptions>

            <div>
              <Typography.Title level={5}>Description</Typography.Title>
              <Typography.Paragraph style={{ whiteSpace: 'pre-wrap' }}>{selected.description}</Typography.Paragraph>
            </div>

            <FollowUpNote key={selected.id} report={selected} />

            <div>
              <Typography.Title level={5}>Changer le statut</Typography.Title>
              <Flex wrap gap={8}>
                {REPORT_STATUSES.filter((s) => s !== selected.status).map((status) => (
                  <Button
                    key={status}
                    type={status === 'resolved' ? 'primary' : 'default'}
                    loading={updateStatus.isPending && updateStatus.variables?.status === status}
                    onClick={() => updateStatus.mutate({ id: selected.id, status })}
                  >
                    {REPORT_STATUS_META[status].label}
                  </Button>
                ))}
              </Flex>
            </div>
          </Flex>
        )}
      </Drawer>
    </Card>
  )
}
