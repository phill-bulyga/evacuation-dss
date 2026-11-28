import { useState } from 'react'
import { type ReactNode } from 'react'
import MyLocationRoundedIcon from '@mui/icons-material/MyLocationRounded'
import { Box, Button, Card, Stack, TextField, Typography } from '@mui/material'
import { monitor } from './api'
import { useRemote } from './hooks'
import { date, Empty, modalities, num, Pending, short } from './shared'

type Pick = (coordinates: [number, number]) => void

export function Nearby({ dataset, inspect, children }: {
  dataset: string; inspect: (event: number) => void
  children: (pick?: Pick) => ReactNode
}) {
  const [picking, setPicking] = useState(false)
  const [longitude, setLongitude] = useState('')
  const [latitude, setLatitude] = useState('')
  const [radius, setRadius] = useState('2500')
  const [request, setRequest] = useState<[number, number, number] | null>(null)
  const [version, setVersion] = useState(0)
  const found = useRemote(signal => request ? monitor.nearby(dataset, ...request, signal) : Promise.resolve([]),
    dataset + ':' + (request?.join(',') ?? ''), version)
  return <Stack spacing={2}>
    {children(picking ? ([lng, lat]) => {
      setLongitude(lng.toFixed(6)); setLatitude(lat.toFixed(6)); setPicking(false)
    } : undefined)}
    <Card className="monitor-panel">
      <div className="monitor-panel-head">
        <Box>
          <Typography variant="h6">Ближайшие наблюдения</Typography>
          <Typography variant="body2" color="text.secondary">Поиск среди обработанных событий выбранного набора</Typography>
        </Box>
        <Button startIcon={<MyLocationRoundedIcon />} onClick={() => setPicking(value => !value)} aria-pressed={picking}>
          {picking ? 'Отменить выбор' : 'Выбрать точку на карте'}
        </Button>
      </div>
      {picking && <Typography variant="body2" color="text.secondary" mb={1}>Нажмите на точку карты. Координаты появятся в форме.</Typography>}
      <Box component="form" className="monitor-form-row" mt={1.5} mb={1.5}
        onSubmit={event => {
          event.preventDefault()
          setRequest([Number(longitude), Number(latitude), Number(radius)])
          setVersion(version + 1)
        }}>
        <TextField size="small" type="number" label="Долгота" required value={longitude}
          onChange={event => setLongitude(event.target.value)}
          slotProps={{ htmlInput: { min: -180, max: 180, step: 'any' } }} />
        <TextField size="small" type="number" label="Широта" required value={latitude}
          onChange={event => setLatitude(event.target.value)}
          slotProps={{ htmlInput: { min: -90, max: 90, step: 'any' } }} />
        <TextField size="small" type="number" label="Радиус, м" required value={radius}
          onChange={event => setRadius(event.target.value)}
          slotProps={{ htmlInput: { min: 1, max: 200000, step: 'any' } }} />
        <Button type="submit" variant="contained">Найти наблюдения</Button>
      </Box>
      {request && <>
        <Pending remote={found} />
        {found.data?.length === 0 && <Empty>В заданном радиусе нет наблюдений.</Empty>}
        {found.data?.map(item => <Button key={item.raw_id} className="monitor-event-line"
          onClick={() => inspect(item.raw_id)} fullWidth>
          <Box component="span" minWidth={0} textAlign="left">
            <Typography component="span" variant="body2" display="block" fontWeight={700}>{short(item.source_id)} · {item.event_id}</Typography>
            <Typography component="span" variant="caption" display="block" color="text.secondary">{modalities[item.modality]} · {date(item.event_time)}</Typography>
          </Box>
          <Typography component="span" variant="body2">{num(item.distance_m, 1)} м</Typography>
        </Button>)}
      </>}
    </Card>
  </Stack>
}
