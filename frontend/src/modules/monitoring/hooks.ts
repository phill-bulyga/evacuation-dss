import { useEffect, useRef, useState } from 'react'

export interface Remote<T> { data: T | undefined; loading: boolean; error: string | undefined }

export function useRemote<T>(
  load: (signal: AbortSignal) => Promise<T>, key: string, version: number,
): Remote<T> {
  const loader = useRef(load)
  loader.current = load
  const [result, setResult] = useState<Remote<T> & { key: string }>({
    data: undefined, key, loading: true, error: undefined,
  })
  useEffect(() => {
    const controller = new AbortController()
    // Refreshes stay in the background. A new filter never reuses data from the prior filter.
    loader.current(controller.signal).then(data => {
      if (!controller.signal.aborted) setResult({ key, data, loading: false, error: undefined })
    }).catch((reason: unknown) => {
      if (!controller.signal.aborted) setResult(previous => ({
        key, data: previous.key === key ? previous.data : undefined, loading: false,
        error: reason instanceof Error ? reason.message : 'Не удалось загрузить данные',
      }))
    })
    return () => controller.abort()
  }, [key, version])
  return result.key === key ? result : { data: undefined, loading: true, error: undefined }
}

export function useMonitoringUpdates() {
  const [connection, setConnection] = useState<'connecting' | 'live' | 'polling'>('connecting')
  const [version, setVersion] = useState(0)
  useEffect(() => {
    let closed = false
    let socket: WebSocket | undefined
    let retry: number | undefined
    let poll: number | undefined
    let delay = 1000
    const refresh = () => setVersion(value => value + 1)
    const open = () => {
      const url = new URL('/ws/monitoring', window.location.href)
      url.protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
      const current = new WebSocket(url)
      socket = current
      current.onopen = () => {
        if (closed) return
        setConnection('live')
        window.clearInterval(poll)
        poll = undefined
        delay = 1000
        refresh()
      }
      current.onmessage = event => {
        if (closed) return
        try {
          const update = JSON.parse(event.data)
          if (update.version === '1.0' && (update.type === 'refresh' || update.type === 'heartbeat')) refresh()
        } catch {
          // Unknown formats are ignored.
        }
      }
      current.onerror = () => current.close()
      current.onclose = () => {
        if (closed) return
        setConnection('polling')
        if (poll === undefined) poll = window.setInterval(refresh, 6000)
        retry = window.setTimeout(open, delay)
        delay = Math.min(delay * 2, 15000)
      }
    }
    open()
    // A slow handshake must not prevent REST refresh.
    poll = window.setInterval(refresh, 6000)
    return () => {
      closed = true
      socket?.close()
      window.clearTimeout(retry)
      window.clearInterval(poll)
    }
  }, [])
  return { connection, version, refresh: () => setVersion(value => value + 1) }
}
