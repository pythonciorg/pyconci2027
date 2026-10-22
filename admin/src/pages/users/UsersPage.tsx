import { useState } from 'react'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { App, Alert, Card, Flex, Input, Popconfirm, Select, Switch, Table, Tag, Typography } from 'antd'
import type { TableColumnsType } from 'antd'
import dayjs from 'dayjs'

import { api } from '../../api/client'
import type { Page, Role, User } from '../../api/types'
import { useAuth } from '../../auth/AuthContext'
import { ROLE_LABELS } from '../../layout/navigation'

const ROLES = Object.keys(ROLE_LABELS) as Role[]
const ROLE_COLORS: Record<Role, string> = { admin: 'red', moderator: 'purple', staff: 'blue', participant: 'default' }
const PAGE_SIZE = 20

type ActiveFilter = 'tous' | 'actifs' | 'inactifs'

export default function UsersPage() {
  const { message } = App.useApp()
  const queryClient = useQueryClient()
  const { user: me } = useAuth()
  const [search, setSearch] = useState('')
  const [role, setRole] = useState<Role | undefined>()
  const [active, setActive] = useState<ActiveFilter>('tous')
  const [page, setPage] = useState(1)

  // Recherche et filtres côté API : la liste des comptes peut être longue.
  const params = new URLSearchParams({ page: String(page), page_size: String(PAGE_SIZE) })
  if (search) params.set('q', search)
  if (role) params.set('role', role)
  if (active !== 'tous') params.set('is_active', String(active === 'actifs'))

  const { data, isFetching, error } = useQuery({
    queryKey: ['admin-users', params.toString()],
    queryFn: () => api<Page<User>>(`/admin/users/?${params}`),
    placeholderData: keepPreviousData,
  })

  const updateUser = useMutation({
    mutationFn: ({ id, ...changes }: { id: number; role?: Role; is_active?: boolean }) =>
      api<User>(`/admin/users/${id}`, { method: 'PATCH', body: changes }),
    onSuccess: (updated) => {
      message.success(`Compte ${updated.email} mis à jour`)
      queryClient.invalidateQueries({ queryKey: ['admin-users'] })
    },
    onError: (err) => message.error(err.message),
  })

  // Tout changement de filtre ramène à la première page.
  const resetPage = <T,>(setter: (value: T) => void) => (value: T) => {
    setter(value)
    setPage(1)
  }

  const columns: TableColumnsType<User> = [
    {
      title: 'Compte',
      key: 'account',
      render: (_, row) => (
        <>
          <div>{row.full_name || <Typography.Text type="secondary">Sans nom</Typography.Text>}</div>
          <Typography.Text type="secondary">{row.email}</Typography.Text>
        </>
      ),
    },
    {
      title: 'Rôle',
      dataIndex: 'role',
      width: 190,
      render: (value: Role, row) =>
        row.id === me?.id ? (
          <Tag color={ROLE_COLORS[value]}>{ROLE_LABELS[value]} (vous)</Tag>
        ) : (
          <Select<Role>
            value={value}
            style={{ width: 160 }}
            loading={updateUser.isPending && updateUser.variables?.id === row.id}
            onChange={(newRole) => updateUser.mutate({ id: row.id, role: newRole })}
            options={ROLES.map((r) => ({ value: r, label: ROLE_LABELS[r] }))}
          />
        ),
    },
    {
      title: 'Actif',
      dataIndex: 'is_active',
      width: 90,
      render: (isActive: boolean, row) =>
        isActive ? (
          <Popconfirm
            title="Désactiver ce compte ?"
            description="La personne ne pourra plus se connecter."
            okText="Désactiver"
            okButtonProps={{ danger: true }}
            cancelText="Annuler"
            disabled={row.id === me?.id}
            onConfirm={() => updateUser.mutateAsync({ id: row.id, is_active: false })}
          >
            <Switch checked disabled={row.id === me?.id} />
          </Popconfirm>
        ) : (
          <Switch checked={false} onChange={() => updateUser.mutate({ id: row.id, is_active: true })} />
        ),
    },
    {
      title: 'Inscrit le',
      dataIndex: 'created_at',
      width: 120,
      responsive: ['md'],
      render: (date: string) => dayjs(date).format('DD/MM/YYYY'),
    },
  ]

  return (
    <Card title="Utilisateurs">
      {error && <Alert type="error" title={error.message} showIcon style={{ marginBottom: 16 }} />}

      <Flex wrap gap={12} style={{ marginBottom: 16 }}>
        <Input.Search
          placeholder="Email ou nom"
          allowClear
          onSearch={resetPage(setSearch)}
          style={{ maxWidth: 280 }}
        />
        <Select<Role>
          placeholder="Tous les rôles"
          allowClear
          value={role}
          onChange={resetPage(setRole)}
          options={ROLES.map((r) => ({ value: r, label: ROLE_LABELS[r] }))}
          style={{ width: 170 }}
        />
        <Select<ActiveFilter>
          value={active}
          onChange={resetPage(setActive)}
          options={[
            { value: 'tous', label: 'Actifs et inactifs' },
            { value: 'actifs', label: 'Actifs' },
            { value: 'inactifs', label: 'Inactifs' },
          ]}
          style={{ width: 170 }}
        />
      </Flex>

      <Table<User>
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
          showTotal: (total) => `${total} compte${total > 1 ? 's' : ''}`,
        }}
        locale={{ emptyText: 'Aucun compte' }}
      />
    </Card>
  )
}
