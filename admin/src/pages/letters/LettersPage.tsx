import { useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Alert, App, Button, Card, Flex, Input, Modal, Popconfirm, Progress, Space, Spin, Table, Tabs, Tag, Typography } from 'antd'
import type { GetRef, TableColumnsType } from 'antd'
import { BoldOutlined, EyeOutlined, FontSizeOutlined, SendOutlined, UnorderedListOutlined } from '@ant-design/icons'

import { api, ApiError } from '../../api/client'
import type { CFPSubmission, EmailTemplate, Speaker, TemplateKey } from '../../api/types'
import { formatDateTime } from '../../format'

interface Recipient {
  id: number
  name: string
  email: string
  detail: string
  sentAt: string | null
}

const sendPath = (key: TemplateKey, id: number) =>
  key === 'speaker_info' ? `/admin/speakers/${id}/send-info` : `/admin/cfp/${id}/send-decision`

// Recréé (key) quand le texte enregistré change, ce qui remet le brouillon à zéro.
function TemplateEditor({ template, onDirty }: { template: EmailTemplate; onDirty: (dirty: boolean) => void }) {
  const { message } = App.useApp()
  const queryClient = useQueryClient()
  const [subject, setSubject] = useState(template.subject)
  const [body, setBody] = useState(template.body)
  const [preview, setPreview] = useState<{ subject: string; html: string } | null>(null)
  const area = useRef<GetRef<typeof Input.TextArea>>(null)
  const path = `/admin/email-templates/${template.key}`
  const dirty = subject !== template.subject || body !== template.body

  const change = (nextSubject: string, nextBody: string) => {
    setSubject(nextSubject)
    setBody(nextBody)
    onDirty(nextSubject !== template.subject || nextBody !== template.body)
  }

  const store = (saved: EmailTemplate) => {
    queryClient.setQueryData<EmailTemplate[]>(['email-templates'], (list) =>
      list?.map((t) => (t.key === saved.key ? saved : t)),
    )
    onDirty(false)
  }
  const onError = (err: Error) => {
    message.error(err.message)
  }

  const save = useMutation({
    mutationFn: () => api<EmailTemplate>(path, { method: 'PUT', body: { subject, body } }),
    onSuccess: (saved) => {
      message.success('Courrier enregistré')
      store(saved)
    },
    onError,
  })
  const reset = useMutation({
    mutationFn: () => api<EmailTemplate>(path, { method: 'DELETE' }),
    onSuccess: store,
    onError,
  })
  const showPreview = useMutation({
    mutationFn: () => api<{ subject: string; html: string }>(`${path}/preview`, { method: 'POST', body: { subject, body } }),
    onSuccess: setPreview,
    onError,
  })
  const sendTest = useMutation({
    mutationFn: () => api<{ recipient: string }>(`${path}/test`, { method: 'POST', body: { subject, body } }),
    onSuccess: ({ recipient }) => message.success(`Email de test envoyé à ${recipient}`),
    onError,
  })

  // Entoure la sélection (gras) ou insère un texte à l'endroit du curseur.
  const insert = (before: string, after = '', sample = '') => {
    const input = area.current?.resizableTextArea?.textArea
    const start = input?.selectionStart ?? body.length
    const end = input?.selectionEnd ?? body.length
    const text = body.slice(start, end) || sample
    change(subject, body.slice(0, start) + before + text + after + body.slice(end))
    requestAnimationFrame(() => {
      input?.focus()
      input?.setSelectionRange(start + before.length, start + before.length + text.length)
    })
  }

  return (
    <Flex vertical gap={12}>
      <label>
        <Typography.Text strong>Objet</Typography.Text>
        <Input value={subject} maxLength={255} onChange={(e) => change(e.target.value, body)} />
      </label>
      <Space wrap>
        <Button icon={<BoldOutlined />} onClick={() => insert('**', '**', 'texte')}>
          Gras
        </Button>
        <Button icon={<FontSizeOutlined />} onClick={() => insert('\n\n# ', '\n\n', 'Titre')}>
          Titre
        </Button>
        <Button icon={<UnorderedListOutlined />} onClick={() => insert('\n\n- ', '\n\n', 'élément')}>
          Liste
        </Button>
        {Object.entries(template.variables).map(([name, help]) => (
          <Button key={name} type="dashed" title={help} onClick={() => insert(`{${name}}`)}>
            {`{${name}}`}
          </Button>
        ))}
      </Space>
      <Input.TextArea
        ref={area}
        aria-label="Texte du courrier"
        value={body}
        maxLength={20000}
        autoSize={{ minRows: 12, maxRows: 28 }}
        onChange={(e) => change(subject, e.target.value)}
      />
      <Typography.Text type="secondary">
        Remplacés à l’envoi — {Object.entries(template.variables).map(([name, help]) => `{${name}} : ${help}`).join(' · ')}
      </Typography.Text>
      <Space wrap>
        <Button type="primary" disabled={!dirty} loading={save.isPending} onClick={() => save.mutate()}>
          Enregistrer
        </Button>
        <Button icon={<EyeOutlined />} loading={showPreview.isPending} onClick={() => showPreview.mutate()}>
          Aperçu
        </Button>
        <Button loading={sendTest.isPending} onClick={() => sendTest.mutate()}>
          M’envoyer un test
        </Button>
        {!template.is_default && (
          <Popconfirm title="Remettre le texte d’origine ?" okText="Remettre" cancelText="Annuler" onConfirm={() => reset.mutate()}>
            <Button type="link">Texte d’origine</Button>
          </Popconfirm>
        )}
      </Space>

      <Modal title={preview?.subject} open={preview !== null} onCancel={() => setPreview(null)} footer={null} width={720}>
        {/* sandbox : le contenu du courrier ne peut rien exécuter. */}
        <iframe title="Aperçu du courrier" sandbox="" srcDoc={preview?.html} style={{ width: '100%', height: 520, border: 0 }} />
      </Modal>
    </Flex>
  )
}

function Recipients({ template, recipients, dirty }: { template: EmailTemplate; recipients: Recipient[]; dirty: boolean }) {
  const { message } = App.useApp()
  const queryClient = useQueryClient()
  const [progress, setProgress] = useState<{ done: number; total: number } | null>(null)
  const [failures, setFailures] = useState<string[]>([])
  const pending = recipients.filter((r) => !r.sentAt)

  // Un email à la fois : une erreur n'arrête pas les autres, et rien n'est envoyé deux fois.
  const send = async (targets: Recipient[], force = false) => {
    setFailures([])
    setProgress({ done: 0, total: targets.length })
    const errors: string[] = []
    for (const [index, target] of targets.entries()) {
      try {
        await api(`${sendPath(template.key, target.id)}${force ? '?force=true' : ''}`, { method: 'POST' })
      } catch (err) {
        // 409 : déjà envoyé entre-temps, par exemple depuis un autre onglet.
        if (!(err instanceof ApiError && err.status === 409)) errors.push(`${target.email} : ${(err as Error).message}`)
        if (err instanceof ApiError && err.status === 401) break
      }
      setProgress({ done: index + 1, total: targets.length })
    }
    setProgress(null)
    setFailures(errors)
    if (!errors.length) message.success(targets.length > 1 ? 'Tous les courriers sont partis' : 'Courrier envoyé')
    queryClient.invalidateQueries({ queryKey: ['cfp-submissions'] })
    queryClient.invalidateQueries({ queryKey: ['admin-speakers'] })
  }

  const columns: TableColumnsType<Recipient> = [
    {
      title: 'Destinataire',
      key: 'name',
      render: (_, row) => (
        <>
          <Typography.Text strong>{row.name}</Typography.Text>
          <div>
            <Typography.Text type="secondary">{row.email}</Typography.Text>
          </div>
        </>
      ),
    },
    { title: 'Proposition', dataIndex: 'detail', responsive: ['md'], hidden: template.key === 'speaker_info' },
    {
      title: 'Envoi',
      key: 'sent',
      width: 230,
      render: (_, row) => (row.sentAt ? <Tag color="green">Envoyé le {formatDateTime(row.sentAt)}</Tag> : <Tag>À envoyer</Tag>),
    },
    {
      title: '',
      key: 'action',
      width: 120,
      render: (_, row) => (
        <Popconfirm
          title={row.sentAt ? 'Renvoyer ce courrier ?' : 'Envoyer ce courrier ?'}
          description={row.email}
          okText="Envoyer"
          cancelText="Annuler"
          onConfirm={() => void send([row], row.sentAt !== null)}
        >
          <Button size="small" disabled={dirty || progress !== null}>
            {row.sentAt ? 'Renvoyer' : 'Envoyer'}
          </Button>
        </Popconfirm>
      ),
    },
  ]

  return (
    <Flex vertical gap={12}>
      <Flex justify="space-between" align="center" wrap gap={12}>
        <Typography.Text>
          {recipients.length - pending.length} envoyé(s) sur {recipients.length}
        </Typography.Text>
        <Popconfirm
          title={`Envoyer à ${pending.length} destinataire(s) ?`}
          description="Les emails partent tout de suite. Gardez cette page ouverte."
          okText="Envoyer"
          cancelText="Annuler"
          onConfirm={() => void send(pending)}
        >
          <Button type="primary" icon={<SendOutlined />} disabled={dirty || !pending.length || progress !== null}>
            Envoyer aux {pending.length} restant(s)
          </Button>
        </Popconfirm>
      </Flex>
      {dirty && <Alert type="warning" showIcon title="Enregistrez le courrier avant de l’envoyer." />}
      {progress && (
        <Progress percent={Math.round((progress.done / progress.total) * 100)} format={() => `${progress.done}/${progress.total}`} />
      )}
      {failures.length > 0 && (
        <Alert
          type="error"
          showIcon
          title={`${failures.length} courrier(s) non envoyé(s) : vous pouvez relancer l’envoi`}
          description={failures.map((failure) => (
            <div key={failure}>{failure}</div>
          ))}
        />
      )}
      <Table<Recipient>
        rowKey="id"
        size="small"
        columns={columns}
        dataSource={recipients}
        pagination={{ pageSize: 20, hideOnSinglePage: true }}
        locale={{ emptyText: 'Aucun destinataire' }}
      />
    </Flex>
  )
}

function LetterTab({ template, recipients }: { template: EmailTemplate; recipients: Recipient[] }) {
  const [dirty, setDirty] = useState(false)
  return (
    <Flex vertical gap={32}>
      <TemplateEditor key={`${template.subject}\n${template.body}`} template={template} onDirty={setDirty} />
      <Recipients template={template} recipients={recipients} dirty={dirty} />
    </Flex>
  )
}

export default function LettersPage() {
  const templates = useQuery({
    queryKey: ['email-templates'],
    queryFn: () => api<EmailTemplate[]>('/admin/email-templates'),
  })
  const submissions = useQuery({
    queryKey: ['cfp-submissions'],
    queryFn: () => api<CFPSubmission[]>('/cfp/submissions'),
  })
  const speakers = useQuery({ queryKey: ['admin-speakers'], queryFn: () => api<Speaker[]>('/admin/speakers') })
  const error = templates.error ?? submissions.error ?? speakers.error

  const recipientsOf = (key: TemplateKey): Recipient[] => {
    if (key === 'speaker_info') {
      return (speakers.data ?? [])
        .filter((s) => s.email)
        .map((s) => ({ id: s.id, name: s.name, email: s.email!, detail: '', sentAt: s.info_emailed_at }))
    }
    const status = key === 'cfp_accepted' ? 'accepté' : 'refusé'
    return (submissions.data ?? [])
      .filter((s) => s.status === status && s.speaker)
      .map((s) => ({
        id: s.id,
        name: s.speaker!.full_name || s.speaker!.email,
        email: s.speaker!.email,
        detail: s.title,
        sentAt: s.decision_emailed_status === s.status ? s.decision_emailed_at : null,
      }))
  }

  return (
    <Card title="Courriers aux speakers">
      {error && <Alert type="error" title={error.message} showIcon style={{ marginBottom: 16 }} />}
      {templates.isLoading || submissions.isLoading || speakers.isLoading ? (
        <Spin />
      ) : (
        <Tabs
          items={templates.data?.map((template) => ({
            key: template.key,
            label: template.label,
            children: <LetterTab template={template} recipients={recipientsOf(template.key)} />,
          }))}
        />
      )}
    </Card>
  )
}
