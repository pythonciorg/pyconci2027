import { useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { useMutation } from '@tanstack/react-query'
import { Alert, Button, Card, Flex, Input, List, Tag, Typography, theme } from 'antd'
import { CheckCircleFilled, CloseCircleFilled, WarningFilled } from '@ant-design/icons'
import { Html5Qrcode } from 'html5-qrcode'
import dayjs from 'dayjs'

import { api, ApiError } from '../../api/client'
import type { TicketVerifyResult } from '../../api/types'

const SCANNER_ID = 'ticket-scanner'
// Le même code lu plusieurs fois de suite par la caméra n'est envoyé qu'une fois.
const SAME_CODE_DELAY_MS = 4000

// Démarrages et arrêts de la caméra, exécutés l'un après l'autre : en développement, React monte
// l'écran deux fois de suite, et deux scanners ne peuvent pas ouvrir la caméra en même temps.
let cameraQueue: Promise<unknown> = Promise.resolve()

type Verdict = 'ok' | 'used' | 'refused'

interface ScanResult {
  code: string
  verdict: Verdict
  title: string
  ticket: TicketVerifyResult | null
  at: string
}

function toResult(code: string, ticket: TicketVerifyResult): Omit<ScanResult, 'at'> {
  if (ticket.valid) return { code, verdict: 'ok', title: 'Entrée autorisée', ticket }
  if (ticket.status === 'utilisé') return { code, verdict: 'used', title: 'Billet déjà utilisé', ticket }
  return { code, verdict: 'refused', title: 'Billet annulé', ticket }
}

export default function ScanPage() {
  const { token } = theme.useToken()
  const [result, setResult] = useState<ScanResult | null>(null)
  const [history, setHistory] = useState<ScanResult[]>([])
  const [cameraError, setCameraError] = useState<string | null>(null)
  const [manualCode, setManualCode] = useState('')
  const lastScan = useRef({ code: '', time: 0 })

  const verdictStyle: Record<Verdict, { color: string; background: string; icon: ReactNode }> = {
    ok: { color: token.colorSuccess, background: token.colorSuccessBg, icon: <CheckCircleFilled /> },
    used: { color: token.colorWarning, background: token.colorWarningBg, icon: <WarningFilled /> },
    refused: { color: token.colorError, background: token.colorErrorBg, icon: <CloseCircleFilled /> },
  }

  const verify = useMutation({
    // Attention : un appel réussi marque le billet « utilisé » côté API.
    mutationFn: (code: string) =>
      api<TicketVerifyResult>(`/tickets/${encodeURIComponent(code)}/verify`, { method: 'POST' }),
    onSuccess: (ticket, code) => show(toResult(code, ticket)),
    onError: (err, code) =>
      show({
        code,
        verdict: 'refused',
        title: err instanceof ApiError && err.status === 404 ? 'Billet inconnu' : err.message,
        ticket: null,
      }),
  })

  function show(verdict: Omit<ScanResult, 'at'>) {
    const scan = { ...verdict, at: new Date().toISOString() }
    setResult(scan)
    setHistory((previous) => [scan, ...previous].slice(0, 20))
    // Retour physique : une vibration courte si c'est bon, longue sinon (téléphones Android).
    navigator.vibrate?.(scan.verdict === 'ok' ? 150 : [300, 100, 300])
  }

  // Lu dans le callback de la caméra, qui ne voit pas les nouveaux rendus.
  const submitRef = useRef<(code: string) => void>(() => {})
  useEffect(() => {
    submitRef.current = (code: string) => {
      const now = Date.now()
      if (verify.isPending) return
      if (code === lastScan.current.code && now - lastScan.current.time < SAME_CODE_DELAY_MS) return
      lastScan.current = { code, time: now }
      verify.mutate(code)
    }
  })

  useEffect(() => {
    let scanner: Html5Qrcode | null = null
    let unmounted = false
    cameraQueue = cameraQueue.then(async () => {
      if (unmounted) return
      scanner = new Html5Qrcode(SCANNER_ID, false)
      try {
        await scanner.start(
          { facingMode: 'environment' },
          {
            fps: 10,
            qrbox: (width, height) => {
              const size = Math.floor(Math.min(width, height) * 0.7)
              return { width: size, height: size }
            },
          },
          (decoded) => submitRef.current(decoded.trim()),
          undefined,
        )
      } catch (err) {
        scanner = null
        setCameraError(
          window.isSecureContext
            ? `Caméra indisponible : ${err instanceof Error ? err.message : String(err)}`
            : "La caméra n'est accessible qu'en HTTPS (ou sur localhost).",
        )
      }
    })
    return () => {
      unmounted = true
      cameraQueue = cameraQueue.then(async () => {
        if (!scanner) return
        await scanner.stop().catch(() => {})
        scanner.clear()
      })
    }
  }, [])

  const submitManual = () => {
    const code = manualCode.trim()
    if (!code) return
    lastScan.current = { code: '', time: 0 }
    submitRef.current(code)
    setManualCode('')
  }

  const style = result && verdictStyle[result.verdict]

  return (
    <Flex vertical gap={16} style={{ maxWidth: 560, margin: '0 auto' }}>
      <Card title="Contrôle des billets" styles={{ body: { padding: 12 } }}>
        {cameraError && <Alert type="warning" title={cameraError} showIcon style={{ marginBottom: 12 }} />}
        <div id={SCANNER_ID} style={{ width: '100%', borderRadius: token.borderRadius, overflow: 'hidden' }} />

        <Flex gap={8} style={{ marginTop: 12 }}>
          <Input
            placeholder="Ou saisir le code du billet"
            value={manualCode}
            onChange={(e) => setManualCode(e.target.value)}
            onPressEnter={submitManual}
            allowClear
          />
          <Button type="primary" onClick={submitManual} loading={verify.isPending}>
            Vérifier
          </Button>
        </Flex>
      </Card>

      {result && style && (
        <Card
          style={{ background: style.background, borderColor: style.color }}
          styles={{ body: { textAlign: 'center' } }}
        >
          <div style={{ fontSize: 56, color: style.color, lineHeight: 1 }}>{style.icon}</div>
          <Typography.Title level={3} style={{ margin: '12px 0 4px' }}>
            {result.title}
          </Typography.Title>
          {result.ticket?.customer_name && (
            <Typography.Title level={4} style={{ margin: 0, fontWeight: 500 }}>
              {result.ticket.customer_name}
            </Typography.Title>
          )}
          {result.ticket?.category_name && <Tag style={{ marginTop: 8 }}>{result.ticket.category_name}</Tag>}
          {result.ticket?.note && (
            <Typography.Paragraph type="secondary" style={{ marginTop: 8, marginBottom: 0 }}>
              Note : {result.ticket.note}
            </Typography.Paragraph>
          )}
        </Card>
      )}

      {history.length > 0 && (
        <Card title="Derniers scans" size="small">
          <List
            size="small"
            dataSource={history}
            renderItem={(scan) => (
              <List.Item>
                <Flex justify="space-between" align="center" style={{ width: '100%' }} gap={8}>
                  <span>
                    <span style={{ color: verdictStyle[scan.verdict].color, marginRight: 8 }}>
                      {verdictStyle[scan.verdict].icon}
                    </span>
                    {scan.ticket?.customer_name ?? scan.code}
                  </span>
                  <Typography.Text type="secondary">
                    {scan.title} · {dayjs(scan.at).format('HH:mm:ss')}
                  </Typography.Text>
                </Flex>
              </List.Item>
            )}
          />
        </Card>
      )}
    </Flex>
  )
}
