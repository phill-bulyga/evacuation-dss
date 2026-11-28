import { useEffect, useState } from 'react'
import LockOutlinedIcon from '@mui/icons-material/LockOutlined'
import { Alert, Box, Button, Card, LinearProgress, Stack, TextField, Typography } from '@mui/material'
import { monitor, type AccessView } from './api'
import { Monitoring } from './Monitoring'
import { errorText } from './shared'

export function MonitoringAccess() {
  const [access, setAccess] = useState<AccessView | null>(null)
  const [initializing, setInitializing] = useState(true)
  const [token, setToken] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [reload, setReload] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    monitor.session(controller.signal).then(value => {
      if (!controller.signal.aborted) {
        setAccess(value)
        setInitializing(false)
      }
    }).catch((reason: unknown) => {
      if (!controller.signal.aborted) {
        setError(errorText(reason)); setInitializing(false)
      }
    })
    return () => controller.abort()
  }, [reload])

  useEffect(() => {
    const expired = () => {
      setAccess(current => current?.required && current.role
        ? { required: true, user: null, role: null } : current)
    }
    window.addEventListener('monitoring-session-expired', expired)
    return () => window.removeEventListener('monitoring-session-expired', expired)
  }, [])

  async function signIn() {
    setBusy(true); setError('')
    try { setAccess(await monitor.signIn(token.trim())); setToken('') }
    catch { setError('Вход не выполнен. Проверьте ключ доступа и повторите попытку.') }
    finally { setBusy(false) }
  }

  async function signOut() {
    setError('')
    try { await monitor.signOut(); setAccess({ required: true, user: null, role: null }) }
    catch (reason) { setError(errorText(reason)) }
  }

  if (initializing) return <LinearProgress aria-label="Проверка доступа" />
  if (access?.role) return <Stack spacing={1.5}>
    {error && <Alert severity="error">{error}</Alert>}
    <Monitoring access={access} signOut={() => void signOut()} />
  </Stack>

  return <Card sx={{ maxWidth: 520, mx: 'auto', mt: 4, p: { xs: 2.5, sm: 4 } }}>
    <Stack spacing={2}>
      <LockOutlinedIcon color="primary" />
      <Typography component="h1" variant="h5">Вход в мониторинг</Typography>
      {error && <Alert severity="error">{error}</Alert>}
      {access ? <Box component="form" onSubmit={event => { event.preventDefault(); void signIn() }}>
        <Stack spacing={2}>
          <Typography variant="body2" color="text.secondary">Введите выданный администратором ключ доступа.</Typography>
          <TextField label="Ключ доступа" type="password" autoComplete="off" required
            value={token} onChange={event => setToken(event.target.value)}
            slotProps={{ htmlInput: { maxLength: 256, spellCheck: false } }} />
          <Button type="submit" variant="contained" disabled={busy || !token.trim()}>Войти</Button>
        </Stack>
      </Box> : <Button onClick={() => { setInitializing(true); setError(''); setReload(value => value + 1) }}>
        Повторить проверку
      </Button>}
    </Stack>
  </Card>
}
