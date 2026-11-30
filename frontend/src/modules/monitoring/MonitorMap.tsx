import { useEffect, useRef, useState } from 'react'
import { Box, Chip, Stack, Typography } from '@mui/material'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import type { EventView, Geometry, SourceView, Zone } from './types'
import { date, modalities, short } from './shared'

type MapItem = {
  id: string; label: string; detail: string; kind: string; geometry: Geometry
  color?: string; labelOnMap?: boolean
}
type LayerId = 'zones' | 'sources' | 'events' | 'roads'
const layers: { id: LayerId; label: string; color: string }[] = [
  { id: 'zones', label: 'Зоны', color: '#057f78' },
  { id: 'sources', label: 'Источники', color: '#176890' },
  { id: 'events', label: 'События', color: '#bc6728' },
  { id: 'roads', label: 'Транспорт', color: '#7353a9' },
]
const latLng = ([lng, lat]: [number, number]): L.LatLngTuple => [lat, lng]

function createLayer(item: MapItem, color: string) {
  if (item.geometry.type === 'Polygon') return L.polygon(
    item.geometry.coordinates.map(ring => ring.map(latLng)),
    { color, weight: 2, fillColor: color, fillOpacity: .15 },
  )
  if (item.geometry.type === 'LineString') return L.polyline(
    item.geometry.coordinates.map(latLng), { color, weight: 3 },
  )
  return L.circleMarker(latLng(item.geometry.coordinates), {
    radius: item.labelOnMap ? 8 : 6, color: '#fff', weight: 1.5, fillColor: color, fillOpacity: 1,
  })
}

interface MapProps {
  zones: Zone[]
  sources: SourceView[]
  events: EventView[]
  dataset: string
  pick?: (coordinates: [number, number]) => void
}
export function MonitorMap({ zones, sources, events, dataset, pick }: MapProps) {
  const sourceById = new Map(sources.map(item => [item.source.source_id, item.source]))
  const grouped: Record<LayerId, MapItem[]> = {
    zones: zones.map(zone => ({
      id: zone.zone_id, label: zone.name, detail: short(zone.zone_id),
      kind: 'Пространственная зона', geometry: zone.geometry,
    })),
    sources: sources.flatMap(({ source }) => source.location ? [{
      id: source.source_id, label: source.name, detail: short(source.source_id),
      kind: modalities[source.modality], geometry: source.location,
    }] : []),
    events: [], roads: [],
  }
  // Show only the newest observation per named object or otherwise per source and modality.
  const objects = new Set<string>()
  for (const { event, raw_id } of events) {
    const geometry = event.location ?? sourceById.get(event.source_id)?.location
    if (!geometry) continue
    const key = `${event.modality}:${event.source_id}:${event.object_id ?? ''}`
    if (objects.has(key)) continue
    objects.add(key)
    grouped[event.modality === 'telemetry' ? 'roads' : 'events'].push({
      id: String(raw_id), geometry, kind: modalities[event.modality],
      label: event.object_id ?? event.message ?? short(event.source_id),
      detail: [event.road_status, date(event.event_time)].filter(Boolean).join(' · '),
    })
  }
  return <ObservationMap grouped={grouped} dataset={dataset} pick={pick} />
}

export function ObservationMap({ grouped, dataset, pick, layerIds, label, caption }: {
  grouped: Partial<Record<LayerId, MapItem[]>>
  dataset: string
  pick?: MapProps['pick']
  layerIds?: LayerId[]
  label?: string
  caption?: string
}) {
  const click = useRef(pick)
  click.current = pick
  const element = useRef<HTMLDivElement>(null)
  const map = useRef<L.Map | null>(null)
  const layerGroup = useRef<L.FeatureGroup | null>(null)
  const didFit = useRef(false)
  const [selectedKey, setSelectedKey] = useState<string | null>(null)
  const [visible, setVisible] = useState<Record<LayerId, boolean>>({
    zones: true, sources: true, events: true, roads: true,
  })
  useEffect(() => {
    if (!element.current) return
    const instance = L.map(element.current, { attributionControl: false, zoomAnimation: false, fadeAnimation: false })
    instance.setView([47.221, 38.925], 11)
    instance.on('click', (event: L.LeafletMouseEvent) => {
      const { lng, lat } = event.latlng.wrap()
      click.current?.([lng, lat])
    })
    map.current = instance
    layerGroup.current = L.featureGroup().addTo(instance)
    const observer = new ResizeObserver(() => instance.invalidateSize({ pan: false }))
    observer.observe(element.current)
    return () => {
      observer.disconnect()
      instance.remove()
      map.current = null
      layerGroup.current = null
      didFit.current = false
    }
  }, [])
  useEffect(() => { didFit.current = false; setSelectedKey(null) }, [dataset])
  const enabled = layerIds ? layers.filter(layer => layerIds.includes(layer.id)) : layers
  const shown = enabled.flatMap(layer => visible[layer.id] ? (grouped[layer.id] ?? []).map(item => ({
    item, key: `${layer.id}:${item.id}`, color: item.color ?? layer.color,
  })) : [])
  const selected = shown.find(({ key }) => key === selectedKey)?.item
  const geometryKey = JSON.stringify(shown)
  useEffect(() => {
    const group = layerGroup.current
    if (!group || !map.current) return
    group.clearLayers()
    const items = JSON.parse(geometryKey) as typeof shown
    for (const { item, key, color } of items) {
      const layer = createLayer(item, color)
      const tooltip = document.createElement('span')
      tooltip.textContent = item.label
      layer.bindTooltip(tooltip, item.labelOnMap ? { permanent: true, direction: 'top', offset: [0, -6] } : undefined)
        .on('click', () => setSelectedKey(key)).addTo(group)
    }
    const bounds = group.getBounds()
    if (!didFit.current && bounds.isValid()) {
      map.current.fitBounds(bounds, { padding: [36, 36], maxZoom: 15, animate: false })
      didFit.current = true
    }
  }, [dataset, geometryKey])
  const fit = () => {
    const bounds = layerGroup.current?.getBounds()
    if (bounds?.isValid()) map.current?.fitBounds(bounds, { padding: [36, 36], maxZoom: 15, animate: false })
  }
  return <div>
    <Stack direction="row" gap={0.75} flexWrap="wrap" mb={1.5} aria-label="Слои карты">
      {enabled.map(layer => <Chip key={layer.id} size="small" clickable
        aria-pressed={visible[layer.id]}
        variant={visible[layer.id] ? 'filled' : 'outlined'}
        icon={<span style={{ color: grouped[layer.id]?.length === 1 ? grouped[layer.id]?.[0].color ?? layer.color : layer.color, paddingLeft: 3 }}>●</span>}
        label={`${layer.label} · ${grouped[layer.id]?.length ?? 0}`}
        onClick={() => setVisible(current => ({ ...current, [layer.id]: !current[layer.id] }))} />)}
      <Chip size="small" clickable variant="outlined" label="Показать всё" onClick={fit} />
    </Stack>
    <div className="monitor-map-wrap">
      <div className={pick ? 'monitor-map monitor-map-pick' : 'monitor-map'} ref={element} aria-label={label ?? 'Карта зон и наблюдений'} />
      {!shown.length && <div className="monitor-map-empty">У набора пока нет геометрий</div>}
    </div>
    <Box minHeight={45} pt={1.25}>
      {selected ? <>
        <Typography noWrap variant="body2" fontWeight={700} title={selected.label}>{selected.label}</Typography>
        <Typography variant="caption" color="text.secondary">{selected.kind} · {selected.detail}</Typography>
      </> : <Typography variant="caption" color="text.secondary">
        {caption ?? 'Локальные геометрии · WGS 84'}
      </Typography>}
    </Box>
  </div>
}
