import dayjs from 'dayjs'

export const formatXof = (amount: number) => `${Math.round(amount).toLocaleString('fr-FR')} FCFA`

export const formatDateTime = (date: string) => dayjs(date).format('DD/MM/YYYY HH:mm')
