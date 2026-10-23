import { useEffect, useState } from 'react'
import { Navigate, useLocation } from 'react-router-dom'
import { Alert, Button, Card, Flex, Form, Grid, Input, Typography } from 'antd'
import { LockOutlined, MailOutlined } from '@ant-design/icons'

import { ApiError } from '../api/client'
import { useAuth } from '../auth/AuthContext'
import { tokenStore } from '../auth/tokenStore'
import { BRAND } from '../theme'

const RESEND_DELAY = 60

const errorText = (err: unknown) => (err instanceof Error ? err.message : 'Une erreur est survenue')

export default function LoginPage() {
  const { user, login, verifyCode, resendCode, cancelCode } = useAuth()
  const screens = Grid.useBreakpoint()
  const location = useLocation()
  const savedOtp = tokenStore.getOtp()

  // Si la page est rechargée pendant la saisie du code, on reprend à l'étape « code ».
  const [step, setStep] = useState<'credentials' | 'code'>(savedOtp.token ? 'code' : 'credentials')
  const [email, setEmail] = useState(savedOtp.email ?? '')
  const [code, setCode] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [info, setInfo] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const [cooldown, setCooldown] = useState(0)

  useEffect(() => {
    if (cooldown <= 0) return
    const timer = setTimeout(() => setCooldown((s) => s - 1), 1000)
    return () => clearTimeout(timer)
  }, [cooldown])

  if (user) {
    const from = (location.state as { from?: string } | null)?.from
    return <Navigate to={from && from !== '/login' ? from : '/'} replace />
  }

  async function handleCredentials(values: { email: string; password: string }) {
    setSubmitting(true)
    setError(null)
    try {
      await login(values.email, values.password)
      setEmail(values.email)
      setCode('')
      setInfo(null)
      setStep('code')
      setCooldown(RESEND_DELAY)
    } catch (err) {
      setError(errorText(err))
    } finally {
      setSubmitting(false)
    }
  }

  async function handleCode(value: string) {
    setSubmitting(true)
    setError(null)
    try {
      await verifyCode(value)
      // Une fois connecté, le composant se redirige tout seul (voir « if (user) » plus haut).
    } catch (err) {
      setError(errorText(err))
      setCode('')
      // otp_token expiré ou compte refusé : retour au formulaire de connexion.
      if (err instanceof ApiError && (err.status === 403 || err.message.includes('reconnecter'))) {
        setStep('credentials')
      }
    } finally {
      setSubmitting(false)
    }
  }

  async function handleResend() {
    setError(null)
    try {
      const challenge = await resendCode()
      setInfo(challenge.message)
      setCooldown(RESEND_DELAY)
    } catch (err) {
      if (err instanceof ApiError && err.status === 429 && err.retryAfter) {
        setCooldown(err.retryAfter)
      } else if (err instanceof ApiError && err.status === 400) {
        cancelCode()
        setStep('credentials')
      }
      setError(errorText(err))
    }
  }

  function backToCredentials() {
    cancelCode()
    setError(null)
    setInfo(null)
    setStep('credentials')
  }

  return (
    <Flex style={{ minHeight: '100vh', background: BRAND.page }}>
      {screens.md && (
        <Flex
          vertical
          justify="center"
          align="center"
          gap={28}
          style={{ flex: 1, background: BRAND.green, padding: 48 }}
        >
          <div style={{ background: BRAND.white, borderRadius: 24, padding: '20px 28px', width: '100%', maxWidth: 420 }}>
            <img src="/logo.png" alt="PyCon Abidjan 2027" style={{ width: '100%', display: 'block' }} />
          </div>
          <Typography.Text style={{ color: BRAND.white, fontSize: 18, textAlign: 'center', maxWidth: 380 }}>
            Espace d'organisation : billetterie, programme, propositions et accueil des participants.
          </Typography.Text>
        </Flex>
      )}

      <Flex align="center" justify="center" style={{ flex: 1, padding: 16 }}>
      <Card style={{ width: '100%', maxWidth: 420, border: 'none', boxShadow: '0 10px 40px rgba(17, 49, 44, 0.08)' }} styles={{ body: { padding: 32 } }}>
        {!screens.md && (
          <img src="/logos.png" alt="PyCon Abidjan 2027" style={{ width: 200, display: 'block', margin: '0 auto 16px' }} />
        )}
        <Typography.Title level={3} style={{ marginTop: 0, color: BRAND.green }}>
          Connexion
        </Typography.Title>
        <Typography.Paragraph type="secondary">Réservé à l'équipe d'organisation.</Typography.Paragraph>

        {error && <Alert type="error" title={error} showIcon style={{ marginBottom: 16 }} />}
        {info && !error && <Alert type="success" title={info} showIcon style={{ marginBottom: 16 }} />}

        {step === 'credentials' ? (
          <Form layout="vertical" onFinish={handleCredentials} initialValues={{ email }} requiredMark={false}>
            <Form.Item
              name="email"
              label="Email"
              rules={[{ required: true, type: 'email', message: 'Saisissez un email valide' }]}
            >
              <Input prefix={<MailOutlined />} autoComplete="email" autoFocus />
            </Form.Item>
            <Form.Item name="password" label="Mot de passe" rules={[{ required: true, message: 'Saisissez votre mot de passe' }]}>
              <Input.Password prefix={<LockOutlined />} autoComplete="current-password" />
            </Form.Item>
            <Button type="primary" htmlType="submit" block loading={submitting}>
              Recevoir mon code
            </Button>
          </Form>
        ) : (
          <Flex vertical gap={16}>
            <Typography.Text>
              Un code à 6 chiffres a été envoyé à <strong>{email || 'votre adresse email'}</strong>. Il expire dans 10 minutes.
            </Typography.Text>
            <Input.OTP
              length={6}
              value={code}
              disabled={submitting}
              formatter={(value) => value.replace(/\D/g, '')}
              onChange={(value) => {
                setCode(value)
                // Validation automatique dès que les 6 chiffres sont saisis.
                if (value.length === 6) handleCode(value)
              }}
            />
            <Button type="primary" block loading={submitting} disabled={code.length !== 6} onClick={() => handleCode(code)}>
              Valider
            </Button>
            <Flex justify="space-between">
              <Button type="link" style={{ padding: 0 }} onClick={backToCredentials}>
                ← Changer de compte
              </Button>
              <Button type="link" style={{ padding: 0 }} disabled={cooldown > 0} onClick={handleResend}>
                {cooldown > 0 ? `Renvoyer le code (${cooldown} s)` : 'Renvoyer le code'}
              </Button>
            </Flex>
          </Flex>
        )}
      </Card>
      </Flex>
    </Flex>
  )
}
