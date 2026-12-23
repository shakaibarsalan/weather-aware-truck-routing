import {
  LngLatBounds,
  Map,
  Marker,
  NavigationControl,
  Popup,
  setWorkerUrl,
  type CanvasSource,
  type ExpressionSpecification,
  type GeoJSONSource,
} from 'maplibre-gl'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url'
import { clock } from '../format'
import { LEVELS, levelName } from '../risk'
import type { Checkpoint, Heatmap, Plan, RouteOption } from '../types'
import { HeatField } from './heat'
import { truckAt } from './track'

setWorkerUrl(workerUrl)

const STYLE = 'https://tiles.openfreemap.org/styles/positron'
const EMPTY = { type: 'FeatureCollection' as const, features: [] }

const byLevel: ExpressionSpecification = [
  'match',
  ['get', 'level'],
  ...LEVELS.flatMap(({ color }, level) => [level, color]),
  '#888',
] as unknown as ExpressionSpecification

/**
 * The map and everything drawn on it. It lives outside React: the slider moves the truck and
 * the heatmap many times a second, and none of that needs a new render of the page.
 */
export class TripMap {
  onSelect: (routeId: string) => void = () => {}

  private readonly map: Map
  private readonly ready: Promise<void>
  private readonly popup = new Popup({ offset: 12, maxWidth: '260px', focusAfterOpen: false })
  private checkpoints: Checkpoint[] = [] // of the selected route
  private markers: Marker[] = []
  private trucks: { route: RouteOption; marker: Marker }[] = []
  private heat: HeatField | null = null
  private hour = 0
  private heatVisible = true

  constructor(container: HTMLElement) {
    this.map = new Map({
      container,
      style: STYLE,
      center: [-96, 39],
      zoom: 3.4,
      attributionControl: { compact: true },
      dragRotate: false,
      pitchWithRotate: false,
    })
    this.map.touchZoomRotate.disableRotation()
    this.map.addControl(new NavigationControl({ showCompass: false }), 'top-right')
    this.ready = new Promise((resolve) => {
      this.map.once('load', () => {
        this.addLayers()
        resolve()
      })
    })
  }

  destroy(): void {
    this.map.remove()
  }

  async showPlan(plan: Plan): Promise<void> {
    await this.ready
    this.clear()
    this.source('routes').setData({
      type: 'FeatureCollection',
      features: plan.routes.flatMap((route) =>
        route.stretches.map(({ level, line }) => ({
          type: 'Feature' as const,
          properties: { route: route.id, level },
          geometry: { type: 'LineString' as const, coordinates: line },
        })),
      ),
    })
    const { checkpoints } = plan.routes[0]!
    this.pin(checkpoints[0]!, 'Start')
    this.pin(checkpoints.at(-1)!, 'End')
    this.trucks = plan.routes.map((route) => {
      const element = document.createElement('div')
      element.className = 'truck'
      element.textContent = route.id
      const [, lon, lat] = route.track[0]!
      return { route, marker: new Marker({ element }).setLngLat([lon, lat]).addTo(this.map) }
    })
    void this.select(plan.routes[0]!.id, plan)
    this.showHour(0)

    const bounds = new LngLatBounds()
    for (const { stretches } of plan.routes)
      for (const { line } of stretches) for (const point of line) bounds.extend(point)
    const small = this.map.getContainer().clientWidth < 700
    this.map.fitBounds(bounds, {
      padding: small
        ? { top: 40, bottom: 130, left: 24, right: 24 }
        : { top: 60, bottom: 160, left: 60, right: 60 },
      duration: 900,
    })
  }

  /** Take the last trip off the map. */
  async removePlan(): Promise<void> {
    await this.ready
    this.clear()
    for (const id of ['routes', 'checkpoints']) this.source(id).setData(EMPTY)
  }

  async select(id: string, plan: Plan): Promise<void> {
    await this.ready
    const route = plan.routes.find((r) => r.id === id)!
    for (const layer of ['route', 'route-edge']) this.map.setFilter(layer, ['==', ['get', 'route'], id])
    for (const layer of ['other', 'other-edge']) this.map.setFilter(layer, ['!=', ['get', 'route'], id])
    this.source('checkpoints').setData({
      type: 'FeatureCollection',
      features: route.checkpoints.map((checkpoint, index) => ({
        type: 'Feature' as const,
        properties: { index, level: checkpoint.level },
        geometry: { type: 'Point' as const, coordinates: checkpoint.at },
      })),
    })
    this.checkpoints = route.checkpoints
    for (const truck of this.trucks)
      truck.marker.getElement().classList.toggle('truck-selected', truck.route.id === id)
    this.popup.remove()
  }

  /** Open the details of one checkpoint of the selected route. */
  focus(index: number): void {
    const checkpoint = this.checkpoints[index]
    if (!checkpoint) return
    this.map.easeTo({ center: checkpoint.at, zoom: Math.max(this.map.getZoom(), 6.5), duration: 700 })
    this.open(checkpoint)
  }

  async showHeat(data: Heatmap): Promise<void> {
    await this.ready
    this.removeHeat()
    this.heat = new HeatField(data)
    this.heat.draw(this.hour)
    this.map.addSource('heat', {
      type: 'canvas',
      canvas: this.heat.canvas,
      coordinates: this.heat.corners,
      animate: false,
    })
    this.map.addLayer(
      {
        id: 'heat',
        type: 'raster',
        source: 'heat',
        paint: { 'raster-fade-duration': 0, 'raster-resampling': 'linear' },
        layout: { visibility: this.heatVisible ? 'visible' : 'none' },
      },
      'other-edge',
    )
  }

  toggleHeat(visible: boolean): void {
    this.heatVisible = visible
    if (!this.heat) return
    this.map.setLayoutProperty('heat', 'visibility', visible ? 'visible' : 'none')
    this.showHour(this.hour) // the slider may have moved while it was hidden
  }

  /** Move the trucks and the heatmap to this many hours after departure. */
  showHour(hour: number): void {
    this.hour = hour
    for (const { route, marker } of this.trucks) marker.setLngLat(truckAt(route.track, hour * 3600))
    if (!this.heat || !this.heatVisible) return
    this.heat.draw(hour)
    // Play and pause at once: the map reads the canvas a single time instead of every frame.
    const source = this.map.getSource('heat') as CanvasSource | undefined
    source?.play()
    source?.pause()
    this.map.triggerRepaint()
  }

  private clear(): void {
    this.popup.remove()
    this.removeHeat()
    for (const marker of this.markers) marker.remove()
    for (const { marker } of this.trucks) marker.remove()
    this.markers = []
    this.trucks = []
  }

  private removeHeat(): void {
    if (!this.heat) return
    this.map.removeLayer('heat')
    this.map.removeSource('heat')
    this.heat = null
  }

  private source(id: string): GeoJSONSource {
    return this.map.getSource(id) as GeoJSONSource
  }

  private pin(checkpoint: Checkpoint, text: string): void {
    const element = document.createElement('div')
    element.className = 'pin'
    element.textContent = text
    this.markers.push(
      new Marker({ element, anchor: 'bottom', offset: [0, -18] }).setLngLat(checkpoint.at).addTo(this.map),
    )
  }

  private open(checkpoint: Checkpoint): void {
    const { mile, eta, timezone, level, cause, wind, gust, rain, snow } = checkpoint
    const row = (name: string, value: string, key: string) =>
      `<tr${level && key === cause ? ' class="cause"' : ''}><th>${name}</th><td>${value}</td></tr>`
    // Only numbers and fixed words go into this markup, nothing a user typed.
    this.popup
      .setLngLat(checkpoint.at)
      .setHTML(
        `<p class="popup-title"><span class="pill level-${level}">${levelName(level)}</span>` +
          `Mile ${Math.round(mile)}</p><p>${clock(eta, timezone)}</p><table>` +
          row('Wind', `${wind} mph, gusts ${gust}`, 'wind') +
          row('Rain', `${rain.toFixed(2)} in/hr`, 'rain') +
          row('Snow', `${snow.toFixed(1)} in/hr`, 'snow') +
          '</table>',
      )
      .addTo(this.map)
  }

  private addLayers(): void {
    this.map.addSource('routes', { type: 'geojson', data: EMPTY, tolerance: 0.2 })
    this.map.addSource('checkpoints', { type: 'geojson', data: EMPTY })
    const round = { 'line-cap': 'round', 'line-join': 'round' } as const
    const line = (id: string, width: number, color: string | ExpressionSpecification, opacity = 1) =>
      this.map.addLayer({
        id,
        type: 'line',
        source: 'routes',
        layout: round,
        paint: { 'line-width': width, 'line-color': color, 'line-opacity': opacity },
      })
    line('other-edge', 5, '#ffffff', 0.9)
    line('other', 3, byLevel, 0.6)
    line('route-edge', 9, '#14212b')
    line('route', 5.5, byLevel)
    line('touch', 20, '#000000', 0)
    this.map.addLayer({
      id: 'checkpoints',
      type: 'circle',
      source: 'checkpoints',
      paint: {
        'circle-radius': ['interpolate', ['linear'], ['zoom'], 4, 2.6, 7, 6, 10, 8],
        'circle-color': '#ffffff',
        'circle-stroke-color': '#14212b',
        'circle-stroke-width': 1.5,
      },
    })

    this.map.on('click', 'touch', (event) => {
      const onCheckpoint = this.map.queryRenderedFeatures(event.point, { layers: ['checkpoints'] })
      const id = event.features?.[0]?.properties.route
      if (id && !onCheckpoint.length) this.onSelect(id)
    })
    this.map.on('click', 'checkpoints', (event) => {
      const checkpoint = this.checkpoints[event.features?.[0]?.properties.index]
      if (checkpoint) this.open(checkpoint)
    })
    for (const layer of ['touch', 'checkpoints']) {
      this.map.on('mouseenter', layer, () => (this.map.getCanvas().style.cursor = 'pointer'))
      this.map.on('mouseleave', layer, () => (this.map.getCanvas().style.cursor = ''))
    }
  }
}
