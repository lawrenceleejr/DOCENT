import {
  Button,
  Card,
  Checkbox,
  Group,
  SegmentedControl,
  Select,
  Skeleton,
  Stack,
  Text,
  Title,
  useComputedColorScheme,
} from '@mantine/core';
import { notifications } from '@mantine/notifications';
import { useQuery } from '@tanstack/react-query';
import { divIcon, type LatLngBoundsExpression } from 'leaflet';
import { useMemo, useReducer, useState, type CSSProperties } from 'react';
import { MapContainer, Marker, Popup, TileLayer, useMap, useMapEvents } from 'react-leaflet';

import { basemapFor, MAX_ZOOM } from '../lib/basemap';
import { useTranslation } from 'react-i18next';
import { useNavigate } from 'react-router-dom';
import { safeHref } from '../lib/safeHref';
import { api, ApiError } from '../api/client';
import {
  INSTITUTION_TYPES,
  institutionVenueType,
  type AuthConfig,
  type FederatedMapPoint,
  type InstitutionPoint,
  type InstitutionType,
  type Venue,
  type VenuePoint,
} from '../api/types';
import { FilterCard } from '../components/FilterCard';
import { COLORS, coveredIcon, dotIcon, gapIcon } from '../components/mapIcons';

// Sibling-instance activities are a separate layer; give them a distinct grape
// marker so they never read as local covered/gap/venue dots.
const SIBLING_COLOR = '#ae3ec9';
const siblingIcon = dotIcon(SIBLING_COLOR);
import { useEnumLabel } from '../i18n/enumLabels';
import { useDateTimeFormat } from '../lib/useDateTimeFormat';

interface Bounds {
  south: number;
  north: number;
  west: number;
  east: number;
}

// Round bounds so tiny pans don't spam new queries / cache entries.
function roundBounds(b: Bounds): Bounds {
  const r = (n: number) => Math.round(n * 100) / 100;
  return { south: r(b.south), north: r(b.north), west: r(b.west), east: r(b.east) };
}

// A lat/lon box roughly `km` in every direction from the admin-configured
// center — this sets the map's starting zoom from the coverage radius (#18).
function radiusToBounds(lat: number, lon: number, km: number): LatLngBoundsExpression {
  const dLat = km / 111.32;
  const dLon = km / (111.32 * Math.cos((lat * Math.PI) / 180));
  return [
    [lat - dLat, lon - dLon],
    [lat + dLat, lon + dLon],
  ];
}

function BoundsWatcher({ onChange }: { onChange: (b: Bounds) => void }) {
  const emit = (map: L.Map) => {
    const b = map.getBounds();
    onChange({
      south: b.getSouth(),
      north: b.getNorth(),
      west: b.getWest(),
      east: b.getEast(),
    });
  };
  const map = useMapEvents({
    moveend: () => emit(map),
    zoomend: () => emit(map),
    load: () => emit(map),
  });
  // Emit once on first render.
  useMemo(() => setTimeout(() => emit(map), 0), []); // eslint-disable-line react-hooks/exhaustive-deps
  return null;
}

// Show every institution category by default (including "other"), so nothing is
// silently hidden; the checkboxes + All/None let users narrow it down.
const DEFAULT_TYPES: InstitutionType[] = [...INSTITUTION_TYPES];

// Grid-based, count-thresholded clustering: institutions are only collapsed
// into a summary bubble when MORE THAN CLUSTER_MIN of them fall within the same
// small on-screen cell; otherwise every dot is drawn individually.
const CELL_PX = 46;
const CLUSTER_MIN = 20;

function clusterDivIcon(count: number) {
  return divIcon({
    html: `<div class="dc-cluster">${count.toLocaleString()}</div>`,
    className: '',
    iconSize: [42, 42],
    iconAnchor: [21, 21],
  });
}

function AdaptiveInstitutions({
  institutions,
  onLog,
}: {
  institutions: InstitutionPoint[];
  onLog: (inst: InstitutionPoint) => void;
}) {
  const { t } = useTranslation();
  const enumLabel = useEnumLabel();
  const map = useMap();
  const [tick, bump] = useReducer((x) => x + 1, 0);
  // Recompute the grid whenever the view changes (pan/zoom shifts pixel positions).
  useMapEvents({ moveend: () => bump(), zoomend: () => bump() });

  const { singles, clusters } = useMemo(() => {
    // Aggregate only what's actually in view. Institutions are fetched for
    // outward-rounded bounds (to avoid refetch spam), so counting that
    // off-screen margin inflates edge clusters — filter to the visible map
    // first (#52).
    const view = map.getBounds();
    const cells = new Map<string, InstitutionPoint[]>();
    for (const inst of institutions) {
      if (!view.contains([inst.latitude, inst.longitude])) continue;
      const p = map.latLngToContainerPoint([inst.latitude, inst.longitude]);
      const key = `${Math.floor(p.x / CELL_PX)}:${Math.floor(p.y / CELL_PX)}`;
      const arr = cells.get(key);
      if (arr) arr.push(inst);
      else cells.set(key, [inst]);
    }
    const singles: InstitutionPoint[] = [];
    const clusters: { lat: number; lng: number; count: number }[] = [];
    for (const arr of cells.values()) {
      if (arr.length > CLUSTER_MIN) {
        const lat = arr.reduce((s, i) => s + i.latitude, 0) / arr.length;
        const lng = arr.reduce((s, i) => s + i.longitude, 0) / arr.length;
        clusters.push({ lat, lng, count: arr.length });
      } else {
        singles.push(...arr);
      }
    }
    return { singles, clusters };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [institutions, map, tick]);

  return (
    <>
      {singles.map((inst) => (
        <Marker
          key={`i-${inst.id}`}
          position={[inst.latitude, inst.longitude]}
          icon={inst.covered ? coveredIcon : gapIcon}
          // Reached (green) sits above a coincident sibling marker so an
          // institution both we and a sibling visited reads as reached.
          zIndexOffset={inst.covered ? 1000 : 0}
        >
          <Popup>
            <strong>{inst.name}</strong>
            <br />
            {enumLabel.institutionType(inst.institution_type)}
            {inst.city ? ` · ${inst.city}` : ''}
            <br />
            {inst.covered ? (
              <span>
                {t('map.popupReached', {
                  count: inst.visit_count,
                  formattedCount: inst.visit_count.toLocaleString(),
                })}
              </span>
            ) : (
              <span>{t('map.popupNoVisitsYet')}</span>
            )}
            <br />
            <Button
              size="compact-xs"
              mt={6}
              variant={inst.covered ? 'light' : 'filled'}
              onClick={() => onLog(inst)}
            >
              {t('map.logVisitHere')}
            </Button>
          </Popup>
        </Marker>
      ))}
      {clusters.map((c, i) => (
        <Marker
          key={`c-${i}`}
          position={[c.lat, c.lng]}
          icon={clusterDivIcon(c.count)}
          eventHandlers={{
            click: () => map.setView([c.lat, c.lng], Math.min(map.getZoom() + 2, 18)),
          }}
        />
      ))}
    </>
  );
}

export function MapPage() {
  const { t } = useTranslation();
  const { date } = useDateTimeFormat();
  const enumLabel = useEnumLabel();
  const navigate = useNavigate();
  const scheme = useComputedColorScheme('dark');
  const [bounds, setBounds] = useState<Bounds | null>(null);
  const [types, setTypes] = useState<InstitutionType[]>(DEFAULT_TYPES);
  const [statusFilter, setStatusFilter] = useState<'all' | 'gap' | 'covered'>('all');
  const [mineOnly, setMineOnly] = useState(false);
  const [showSiblings, setShowSiblings] = useState(true);
  const [siblingSource, setSiblingSource] = useState<string | null>(null);

  // Admin-configured starting point (defaults to Tennessee). Shared cache key
  // with Layout's fetch, so this is already warm by the time the page mounts.
  const { data: config } = useQuery({
    queryKey: ['auth', 'config'],
    queryFn: () => api.get<AuthConfig>('/api/auth/config'),
    staleTime: 5 * 60 * 1000,
  });

  // Admin-configured tile source. Keyless by default, with a monochrome
  // treatment so the coloured markers keep reading against a flat background
  // (the PDF report applies the same treatment server-side).
  const basemap = basemapFor(config, scheme === 'dark');

  const rounded = bounds ? roundBounds(bounds) : null;
  const typeParam = types.join(',');

  const { data: institutions = [] } = useQuery({
    queryKey: ['map', 'institutions', rounded, typeParam, statusFilter],
    queryFn: () =>
      api.get<InstitutionPoint[]>('/api/map/institutions', {
        ...rounded!,
        types: typeParam,
        status: statusFilter,
      }),
    enabled: !!rounded && types.length > 0,
  });

  // The venue layer always shows the venues in view; "only my venues" narrows
  // it to the current user's (#21). Honors the same type/status filters.
  const { data: venues = [] } = useQuery({
    queryKey: ['map', 'venues', rounded, typeParam, statusFilter, mineOnly],
    queryFn: () =>
      api.get<VenuePoint[]>('/api/map/venues', {
        ...rounded!,
        mine: mineOnly,
        types: typeParam,
        status: statusFilter,
      }),
    enabled: !!rounded && types.length > 0,
  });

  // Sibling-instance activities: a separate, read-only layer that never affects
  // the local covered/gap counting above.
  const { data: federatedAll = [] } = useQuery({
    queryKey: ['map', 'federated', rounded],
    queryFn: () => api.get<FederatedMapPoint[]>('/api/map/federated', { ...rounded! }),
    enabled: !!rounded && showSiblings && !!config?.has_siblings,
  });

  // Distinct sibling labels present, for the source Select.
  const siblingLabels = useMemo(
    () => Array.from(new Set(federatedAll.map((f) => f.source_label).filter(Boolean))) as string[],
    [federatedAll],
  );
  const federated = useMemo(
    () => (siblingSource ? federatedAll.filter((f) => f.source_label === siblingSource) : federatedAll),
    [federatedAll, siblingSource],
  );

  const gapCount = institutions.filter((i) => !i.covered).length;

  const activeFilterCount =
    (types.length !== DEFAULT_TYPES.length ? 1 : 0) +
    (statusFilter !== 'all' ? 1 : 0) +
    (mineOnly ? 1 : 0) +
    (config?.has_siblings && !showSiblings ? 1 : 0) +
    (config?.has_siblings && siblingSource ? 1 : 0);

  const logVisitHere = async (inst: InstitutionPoint) => {
    try {
      let venue: Venue;
      try {
        venue = await api.post<Venue>('/api/venues', {
          name: inst.name,
          venue_type: institutionVenueType(inst),
          city: inst.city,
          latitude: inst.latitude,
          longitude: inst.longitude,
          institution_id: inst.id,
        });
      } catch (e) {
        // Venue already exists (name+city unique) — find and reuse it.
        if (e instanceof ApiError && e.status === 409) {
          const res = await api.get<{ items: Venue[] }>('/api/venues', { q: inst.name });
          const match = res.items.find((v) => v.name === inst.name) ?? res.items[0];
          if (!match) throw e;
          venue = match;
        } else {
          throw e;
        }
      }
      navigate(`/visits/new?venue=${venue.id}`);
    } catch (e) {
      notifications.show({
        color: 'red',
        title: t('map.couldNotStartVisit'),
        message: e instanceof ApiError ? e.message : t('map.unexpectedError'),
      });
    }
  };

  return (
    <Stack>
      <Group justify="space-between" align="flex-end">
        <div>
          <Title order={2}>{t('map.title')}</Title>
          <Text c="dimmed" size="sm">
            {t('map.gapsPrefix')}{' '}
            {t('map.institutionsInView', {
              count: institutions.length,
              formattedCount: institutions.length.toLocaleString(),
            })}{' '}
            ·{' '}
            {t('map.notYetReached', {
              count: gapCount,
              formattedCount: gapCount.toLocaleString(),
            })}
          </Text>
        </div>
      </Group>

      <FilterCard activeCount={activeFilterCount}>
        <Group justify="space-between" align="center">
          <Group gap="lg">
            <Checkbox.Group
              value={types}
              onChange={(v) => setTypes(v as InstitutionType[])}
            >
              <Group gap="sm" align="center">
                {INSTITUTION_TYPES.map((it) => (
                  <Checkbox key={it} value={it} label={enumLabel.institutionType(it)} />
                ))}
                <Button.Group>
                  <Button
                    size="compact-xs"
                    variant="default"
                    onClick={() => setTypes([...INSTITUTION_TYPES])}
                    disabled={types.length === INSTITUTION_TYPES.length}
                  >
                    {t('common.all')}
                  </Button>
                  <Button
                    size="compact-xs"
                    variant="default"
                    onClick={() => setTypes([])}
                    disabled={types.length === 0}
                  >
                    {t('map.none')}
                  </Button>
                </Button.Group>
              </Group>
            </Checkbox.Group>
            <SegmentedControl
              size="xs"
              value={statusFilter}
              onChange={(v) => setStatusFilter(v as typeof statusFilter)}
              data={[
                { label: t('common.all'), value: 'all' },
                { label: t('map.gapsOnly'), value: 'gap' },
                { label: t('map.reached'), value: 'covered' },
              ]}
            />
            <Checkbox
              label={t('map.showOnlyMyVenues')}
              checked={mineOnly}
              onChange={(e) => setMineOnly(e.currentTarget.checked)}
            />
            {/* Only meaningful when this instance actually federates (#6). */}
            {config?.has_siblings && (
              <>
                <Checkbox
                  label={t('map.showSiblings')}
                  checked={showSiblings}
                  onChange={(e) => setShowSiblings(e.currentTarget.checked)}
                />
                {showSiblings && siblingLabels.length > 1 && (
                  <Select
                    size="xs"
                    placeholder={t('map.allSiblings')}
                    clearable
                    data={siblingLabels}
                    value={siblingSource}
                    onChange={setSiblingSource}
                    w={170}
                  />
                )}
              </>
            )}
          </Group>
          <Group gap="md">
            <LegendDot color={COLORS.gap} label={t('map.legendGap')} />
            <LegendDot color={COLORS.covered} label={t('map.legendReached')} />
            {config?.has_siblings && (
              <LegendDot color={SIBLING_COLOR} label={t('map.legendSibling')} />
            )}
          </Group>
        </Group>
        {/* The two layers look alike but mean different things — say so, and
            note that the header count covers catalog institutions only. */}
        <Text size="xs" c="dimmed" mt="xs">
          {t('map.layersExplainer')}
        </Text>
      </FilterCard>

      {/* The monochrome filter value lives here rather than on MapContainer:
          react-leaflet applies MapContainer's style once, on mount, so a value
          set there would go stale the moment the colour scheme is toggled. */}
      <Card
        withBorder
        p={0}
        style={
          {
            overflow: 'hidden',
            '--basemap-filter': basemap.filter ?? 'none',
          } as CSSProperties
        }
      >
        {!config && <Skeleton height="70vh" radius={0} />}
        {config && (
          // bounds are only read on mount — wait for the config so the map opens
          // framed to the admin-configured center and coverage radius (#18).
          <MapContainer
            bounds={radiusToBounds(
              config.map_center_lat,
              config.map_center_lon,
              config.map_radius_km,
            )}
            boundsOptions={{ padding: [24, 24] }}
            style={{ height: '70vh', width: '100%' }}
            scrollWheelZoom
          >
            <TileLayer
              // Remount on a scheme/source change so Leaflet drops cached tiles.
              key={`${scheme}-${basemap.url}`}
              attribution={basemap.attribution}
              url={basemap.url}
              subdomains="abcd"
              maxZoom={MAX_ZOOM}
              detectRetina={basemap.detectRetina}
              className={basemap.filter ? 'basemap-monochrome' : undefined}
            />
            <BoundsWatcher onChange={setBounds} />

            <AdaptiveInstitutions institutions={institutions} onLog={logVisitHere} />

            {/* Venues are drawn as individual dots (never clustered) so every
                one is always visible. A venue with a visit shows green
                (reached); an un-visited one is "not yet visited" like a gap. */}
            {venues.map((v) => (
                <Marker
                  key={`v-${v.id}`}
                  position={[v.latitude, v.longitude]}
                  // An un-visited venue is the same "not yet visited" as a gap
                  // institution — one marker, no separate colour (#20).
                  icon={v.visited || v.visit_count > 0 ? coveredIcon : gapIcon}
                  // Visited (green) sits above a coincident sibling marker.
                  zIndexOffset={v.visited || v.visit_count > 0 ? 1000 : 0}
                >
                  <Popup>
                    <strong>{v.name}</strong>
                    <br />
                    {enumLabel.venueType(v.venue_type)}
                    {v.city ? ` · ${v.city}` : ''}
                    <br />
                    {t('map.popupVisitCount', {
                      count: v.visit_count,
                      formattedCount: v.visit_count.toLocaleString(),
                    })}
                    <br />
                    <Button size="compact-xs" mt={6} variant="filled" onClick={() => navigate(`/venues/${v.id}`)}>
                      {t('map.openVenue')}
                    </Button>
                  </Popup>
                </Marker>
              ))}

            {/* Sibling-instance activities: a separate, never-clustered layer in
                a distinct grape marker. Read-only — links out to the primary
                instance when a permalink is available. */}
            {showSiblings &&
              federated.map((f, i) => (
                <Marker
                  key={`f-${i}`}
                  position={[f.latitude, f.longitude]}
                  icon={siblingIcon}
                >
                  <Popup>
                    <strong>
                      {f.venue_name ??
                        (f.venue_type ? enumLabel.venueType(f.venue_type) : t('map.legendSibling'))}
                    </strong>
                    {f.source_label && (
                      <>
                        <br />
                        <Text component="span" size="xs" c="dimmed">
                          {t('map.fromSibling', { name: f.source_label })}
                        </Text>
                      </>
                    )}
                    {f.person_name && (
                      <>
                        <br />
                        {f.person_name}
                      </>
                    )}
                    <br />
                    {date(f.visit_date)}
                    <br />
                    {t('map.popupReached', {
                      count: f.people_reached,
                      formattedCount: f.people_reached.toLocaleString(),
                    })}
                    {f.permalink && (
                      <>
                        <br />
                        <Button
                          size="compact-xs"
                          mt={6}
                          variant="light"
                          component="a"
                          href={safeHref(f.permalink)}
                          target="_blank"
                          rel="noopener noreferrer"
                        >
                          {t('map.openOnPrimary')}
                        </Button>
                      </>
                    )}
                  </Popup>
                </Marker>
              ))}
          </MapContainer>
        )}
      </Card>
      <Text size="xs" c="dimmed">
        {t('map.institutionDataAttribution')}{' '}
        {t('map.importMoreRegionsPrefix')} <code>scripts/import-institutions.sh</code>.
      </Text>
    </Stack>
  );
}

function LegendDot({ color, label }: { color: string; label: string }) {
  return (
    <Group gap={6} wrap="nowrap">
      <span
        style={{
          width: 12,
          height: 12,
          borderRadius: '50%',
          background: color,
          display: 'inline-block',
          border: '2px solid #fff',
        }}
      />
      <Text size="xs">{label}</Text>
    </Group>
  );
}
