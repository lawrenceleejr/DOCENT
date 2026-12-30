import {
  ActionIcon,
  Alert,
  Badge,
  Button,
  Card,
  CopyButton,
  Divider,
  Flex,
  Group,
  Modal,
  Select,
  Stack,
  Switch,
  Table,
  TagsInput,
  Text,
  TextInput,
  Title,
  Tooltip,
} from '@mantine/core';
import { useDisclosure } from '@mantine/hooks';
import { notifications } from '@mantine/notifications';
import {
  IconAlertTriangle,
  IconInfoCircle,
  IconLink,
  IconRefresh,
  IconTrash,
} from '@tabler/icons-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { api, ApiError } from '../api/client';
import {
  FEDERATION_INTERVALS,
  type FederationInterval,
  type FederationPeer,
  type FederationPeerPreview,
  type RegistrationSettings,
} from '../api/types';
import { useDateTimeFormat } from '../lib/useDateTimeFormat';

const NOTE_MAX = 500;

/** What went wrong for the siblings whose last sync failed, or null if none. */
function syncErrors(peers: FederationPeer[]): string | null {
  const failed = peers.filter((p) => p.last_status === 'error');
  if (failed.length === 0) return null;
  // The first line has the reason; the rest is a pointer to HTTP docs.
  return failed
    .map((p) => `${p.label || p.feed_url}: ${(p.last_error ?? '').split('\n')[0]}`)
    .join('\n');
}

/** An admin's note on a sibling, saved when they leave the field. */
function PeerNote({ peer, onSave }: { peer: FederationPeer; onSave: (notes: string) => void }) {
  const { t } = useTranslation();
  const [text, setText] = useState(peer.notes ?? '');
  return (
    <TextInput
      size="xs"
      w={200}
      mt={4}
      maxLength={NOTE_MAX}
      aria-label={t('federationCard.noteFor', { label: peer.label || peer.feed_url })}
      placeholder={t('federationCard.addNote')}
      title={text || undefined}
      value={text}
      onChange={(e) => setText(e.currentTarget.value)}
      onBlur={() => text.trim() !== (peer.notes ?? '') && onSave(text.trim())}
      onKeyDown={(e) => {
        if (e.key === 'Enter') e.currentTarget.blur();
        if (e.key === 'Escape') setText(peer.notes ?? '');
      }}
    />
  );
}

export function FederationCard() {
  const { t } = useTranslation();
  const { dateTime } = useDateTimeFormat();
  const queryClient = useQueryClient();

  const { data: settings } = useQuery({
    queryKey: ['admin', 'settings'],
    queryFn: () => api.get<RegistrationSettings>('/api/admin/settings'),
  });

  const { data: peers } = useQuery({
    queryKey: ['admin', 'federation', 'peers'],
    queryFn: () => api.get<FederationPeer[]>('/api/admin/federation/peers'),
  });

  const [feedUrl, setFeedUrl] = useState('');
  const [interval, setInterval] = useState<FederationInterval>('day');
  const [tagFilter, setTagFilter] = useState<string[]>([]);
  const [note, setNote] = useState('');
  const [rotateModalOpen, { open: openRotate, close: closeRotate }] = useDisclosure(false);
  const [preview, setPreview] = useState<FederationPeerPreview | null>(null);
  const [replacing, setReplacing] = useState<FederationPeer | null>(null);
  const [newFeedUrl, setNewFeedUrl] = useState('');

  const intervalOptions = FEDERATION_INTERVALS.map((v) => ({
    value: v,
    label: t(`federationCard.interval_${v}`),
  }));

  const invalidatePeers = () => {
    queryClient.invalidateQueries({ queryKey: ['admin', 'federation', 'peers'] });
  };
  const invalidateMerged = () => {
    queryClient.invalidateQueries({ queryKey: ['visits'] });
    queryClient.invalidateQueries({ queryKey: ['map'] });
    queryClient.invalidateQueries({ queryKey: ['stats'] });
  };
  const showError = (e: unknown) => {
    notifications.show({
      color: 'red',
      title: t('federationCard.couldNotSave'),
      message: e instanceof ApiError ? e.message : t('common.unexpectedError'),
    });
  };

  const reportSync = (synced: FederationPeer[]) => {
    const errors = syncErrors(synced);
    notifications.show(
      errors
        ? {
            color: 'red',
            title: t('federationCard.syncFailed'),
            message: <Text size="sm" style={{ whiteSpace: 'pre-line', wordBreak: 'break-word' }}>{errors}</Text>,
          }
        : { color: 'green', message: t('federationCard.synced') },
    );
  };

  // --- Section 1: publishing ---

  const setPublish = useMutation({
    mutationFn: (value: boolean) =>
      api.patch<RegistrationSettings>('/api/admin/settings', { federation_publish: value }),
    onSuccess: (updated) => {
      queryClient.setQueryData(['admin', 'settings'], updated);
      queryClient.invalidateQueries({ queryKey: ['auth', 'config'] });
      notifications.show({ color: 'green', message: t('federationCard.saved') });
    },
    onError: showError,
  });

  const setPublishPlanned = useMutation({
    mutationFn: (value: boolean) =>
      api.patch<RegistrationSettings>('/api/admin/settings', {
        federation_publish_planned: value,
      }),
    onSuccess: (updated) => {
      queryClient.setQueryData(['admin', 'settings'], updated);
      notifications.show({ color: 'green', message: t('federationCard.saved') });
    },
    onError: showError,
  });

  const rotate = useMutation({
    mutationFn: () =>
      api.post<RegistrationSettings>('/api/admin/federation/rotate-token'),
    onSuccess: (updated) => {
      queryClient.setQueryData(['admin', 'settings'], updated);
      queryClient.invalidateQueries({ queryKey: ['auth', 'config'] });
      closeRotate();
      notifications.show({ color: 'green', message: t('federationCard.tokenRotated') });
    },
    onError: (e) => {
      closeRotate();
      showError(e);
    },
  });

  // --- Section 2: peers ---

  const testFeed = useMutation({
    mutationFn: () =>
      api.post<FederationPeerPreview>('/api/admin/federation/peers/preview', {
        feed_url: feedUrl.trim(),
        interval,
      }),
    onSuccess: (result) => setPreview(result),
    onError: showError,
  });

  const add = useMutation({
    mutationFn: () =>
      api.post<FederationPeer>('/api/admin/federation/peers', {
        feed_url: feedUrl.trim(),
        interval,
        tag_filter: tagFilter,
        notes: note,
      }),
    onSuccess: (peer) => {
      setFeedUrl('');
      setInterval('day');
      setTagFilter([]);
      setNote('');
      setPreview(null);
      invalidatePeers();
      invalidateMerged();
      notifications.show({ color: 'green', message: t('federationCard.added') });
      if (peer.last_status === 'error') reportSync([peer]);
    },
    onError: showError,
  });

  const update = useMutation({
    mutationFn: ({
      id,
      patch,
    }: {
      id: number;
      patch: {
        label?: string;
        interval?: FederationInterval;
        enabled?: boolean;
        tag_filter?: string[];
        notes?: string;
      };
    }) => api.patch<FederationPeer>(`/api/admin/federation/peers/${id}`, patch),
    onSuccess: () => {
      // enabled / tag_filter changes alter what's merged in, so refresh both.
      invalidatePeers();
      invalidateMerged();
    },
    onError: showError,
  });

  const replaceUrl = useMutation({
    mutationFn: (peer: FederationPeer) =>
      api.patch<FederationPeer>(`/api/admin/federation/peers/${peer.id}`, {
        feed_url: newFeedUrl.trim(),
      }),
    // A URL that doesn't work is reported next to the field, not as a toast.
    onSuccess: (peer) => {
      setReplacing(null);
      invalidatePeers();
      invalidateMerged();
      notifications.show({ color: 'green', message: t('federationCard.urlReplaced') });
      if (peer.last_status === 'error' && peer.enabled) reportSync([peer]);
    },
  });
  const openReplace = (peer: FederationPeer) => {
    replaceUrl.reset();
    setNewFeedUrl('');
    setReplacing(peer);
  };

  const syncOne = useMutation({
    mutationFn: (id: number) =>
      api.post<FederationPeer>(`/api/admin/federation/peers/${id}/sync`),
    // The request succeeds even when the sibling couldn't be reached.
    onSuccess: (peer) => {
      invalidatePeers();
      invalidateMerged();
      reportSync([peer]);
    },
    onError: showError,
  });

  const syncAll = useMutation({
    mutationFn: () => api.post<FederationPeer[]>('/api/admin/federation/sync'),
    onSuccess: (synced) => {
      invalidatePeers();
      invalidateMerged();
      reportSync(synced);
    },
    onError: showError,
  });

  const remove = useMutation({
    mutationFn: (id: number) => api.delete(`/api/admin/federation/peers/${id}`),
    onSuccess: () => {
      invalidatePeers();
      invalidateMerged();
      notifications.show({ color: 'green', message: t('federationCard.removed') });
    },
    onError: showError,
  });

  const publishing = settings?.federation_publish ?? false;
  const feed = settings?.federation_feed_url ?? '';
  const feedIsAbsolute = /^https?:\/\//i.test(feed);

  return (
    <Card withBorder p="lg">
      <Title order={3}>{t('federationCard.title')}</Title>
      <Text size="sm" c="dimmed" mb="md">
        {t('federationCard.description')}
      </Text>

      {/* Section 1 — Publishing */}
      <Title order={4} mb="xs">
        {t('federationCard.publishSectionTitle')}
      </Title>
      <Stack gap="sm">
        <Switch
          label={t('federationCard.publishToggle')}
          description={t('federationCard.publishToggleDescription')}
          checked={publishing}
          disabled={setPublish.isPending}
          onChange={(e) => setPublish.mutate(e.currentTarget.checked)}
        />

        {publishing && (
          <Alert
            color={settings?.site_name ? 'blue' : 'yellow'}
            variant="light"
            icon={<IconInfoCircle size={16} />}
          >
            {settings?.site_name
              ? t('federationCard.nameHint', { name: settings.site_name })
              : t('federationCard.nameMissingHint')}
          </Alert>
        )}

        {publishing && feed !== '' && (
          <div>
            <Text size="sm" fw={500} mb={4}>
              {t('federationCard.feedUrlLabel')}
            </Text>
            <Group gap="xs" align="flex-start" wrap="nowrap">
              <TextInput readOnly value={feed} style={{ flex: 1 }} />
              <CopyButton value={feed}>
                {({ copied, copy }) => (
                  <Button variant="light" onClick={copy}>
                    {copied ? t('federationCard.copied') : t('federationCard.copy')}
                  </Button>
                )}
              </CopyButton>
            </Group>
            <Text size="xs" c="dimmed" mt={4}>
              {t('federationCard.feedUrlHelp')}
            </Text>
          </div>
        )}

        {publishing && feed !== '' && !feedIsAbsolute && (
          <Alert color="yellow" variant="light" icon={<IconInfoCircle size={16} />}>
            {t('federationCard.setSiteUrlHint')}
          </Alert>
        )}

        {publishing && feed === '' && (
          <Alert color="yellow" variant="light" icon={<IconInfoCircle size={16} />}>
            {t('federationCard.setSiteUrlHint')}
          </Alert>
        )}

        {publishing && (
          <Switch
            label={t('federationCard.publishPlannedToggle')}
            description={t('federationCard.publishPlannedDescription')}
            checked={settings?.federation_publish_planned ?? false}
            disabled={setPublishPlanned.isPending}
            onChange={(e) => setPublishPlanned.mutate(e.currentTarget.checked)}
          />
        )}

        {publishing && (
          <Group>
            <Button
              variant="outline"
              color="red"
              leftSection={<IconRefresh size={16} />}
              onClick={openRotate}
            >
              {t('federationCard.rotateToken')}
            </Button>
          </Group>
        )}
      </Stack>

      <Modal
        opened={rotateModalOpen}
        onClose={closeRotate}
        title={
          <Group gap="xs">
            <IconAlertTriangle size={20} color="var(--mantine-color-red-6)" />
            <Text fw={700}>{t('federationCard.rotateModalTitle')}</Text>
          </Group>
        }
        centered
      >
        <Stack>
          <Alert color="red" variant="light" icon={<IconAlertTriangle size={16} />}>
            {t('federationCard.rotateModalBody')}
          </Alert>
          <Group justify="flex-end">
            <Button variant="default" onClick={closeRotate} disabled={rotate.isPending}>
              {t('federationCard.rotateCancel')}
            </Button>
            <Button color="red" loading={rotate.isPending} onClick={() => rotate.mutate()}>
              {t('federationCard.rotateConfirm')}
            </Button>
          </Group>
        </Stack>
      </Modal>

      <Divider my="lg" />

      {/* Section 2 — Sibling instances */}
      <Group justify="space-between" mb="xs" wrap="wrap">
        <Title order={4}>{t('federationCard.peersSectionTitle')}</Title>
        <Button
          variant="default"
          size="xs"
          leftSection={<IconRefresh size={14} />}
          loading={syncAll.isPending}
          disabled={(peers?.length ?? 0) === 0}
          onClick={() => syncAll.mutate()}
        >
          {t('federationCard.syncAll')}
        </Button>
      </Group>
      <Text size="sm" c="dimmed" mb="md">
        {t('federationCard.peersSectionDescription')}
      </Text>

      {/* Column on mobile so the long feed-URL field gets a full row instead of
          being crushed next to the select + buttons; inline row on desktop. */}
      <Flex
        direction={{ base: 'column', sm: 'row' }}
        align={{ base: 'stretch', sm: 'flex-end' }}
        gap="sm"
        mb="xs"
      >
        <TextInput
          label={t('federationCard.addFeedUrlLabel')}
          placeholder={t('federationCard.feedUrlPlaceholder')}
          value={feedUrl}
          onChange={(e) => {
            setFeedUrl(e.currentTarget.value);
            setPreview(null);
          }}
          style={{ flex: 1 }}
        />
        <Group align="flex-end" gap="sm" wrap="wrap">
          <Select
            label={t('federationCard.intervalLabel')}
            data={intervalOptions}
            value={interval}
            onChange={(v) => v && setInterval(v as FederationInterval)}
            w={120}
            allowDeselect={false}
          />
          <Button
            variant="default"
            loading={testFeed.isPending}
            disabled={feedUrl.trim().length === 0}
            onClick={() => testFeed.mutate()}
          >
            {t('federationCard.testFeed')}
          </Button>
          <Button
            loading={add.isPending}
            disabled={feedUrl.trim().length === 0}
            onClick={() => add.mutate()}
          >
            {t('federationCard.addPeer')}
          </Button>
        </Group>
      </Flex>

      <TagsInput
        label={t('federationCard.tagFilterLabel')}
        description={t('federationCard.tagFilterDescription')}
        placeholder={tagFilter.length === 0 ? t('federationCard.tagFilterPlaceholder') : undefined}
        value={tagFilter}
        onChange={setTagFilter}
        clearable
        mb="xs"
      />
      <TextInput
        label={t('federationCard.noteLabel')}
        description={t('federationCard.noteDescription')}
        placeholder={t('federationCard.notePlaceholder')}
        maxLength={NOTE_MAX}
        value={note}
        onChange={(e) => setNote(e.currentTarget.value)}
        mb="md"
      />

      {preview && (
        <Alert
          mb="lg"
          variant="light"
          color={preview.ok ? 'green' : 'red'}
          icon={preview.ok ? <IconInfoCircle size={16} /> : <IconAlertTriangle size={16} />}
        >
          {preview.ok
            ? t('federationCard.previewOk', {
                name: preview.instance_name || preview.instance_url || t('federationCard.unknownInstance'),
                count: preview.activity_count,
                formattedCount: preview.activity_count.toLocaleString(),
              })
            : t('federationCard.previewError', { error: preview.error ?? '' })}
        </Alert>
      )}

      <Table.ScrollContainer minWidth={900}>
        <Table highlightOnHover>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>{t('federationCard.colLabel')}</Table.Th>
              <Table.Th>{t('federationCard.colInterval')}</Table.Th>
              <Table.Th>{t('federationCard.colTagFilter')}</Table.Th>
              <Table.Th>{t('federationCard.colEnabled')}</Table.Th>
              <Table.Th>{t('federationCard.colLastSynced')}</Table.Th>
              <Table.Th>{t('federationCard.colNextSync')}</Table.Th>
              <Table.Th>{t('federationCard.colStatus')}</Table.Th>
              <Table.Th>{t('federationCard.colActivities')}</Table.Th>
              <Table.Th>{t('federationCard.colActions')}</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {(peers ?? []).map((peer) => (
              <Table.Tr key={peer.id}>
                <Table.Td>
                  <Text size="sm" style={{ wordBreak: 'break-all' }}>
                    {peer.label || peer.feed_url}
                  </Text>
                  <PeerNote
                    key={peer.notes}
                    peer={peer}
                    onSave={(notes) => update.mutate({ id: peer.id, patch: { notes } })}
                  />
                </Table.Td>
                <Table.Td>
                  <Select
                    size="xs"
                    data={intervalOptions}
                    value={peer.interval}
                    allowDeselect={false}
                    w={100}
                    onChange={(v) =>
                      v && update.mutate({ id: peer.id, patch: { interval: v as FederationInterval } })
                    }
                  />
                </Table.Td>
                <Table.Td>
                  <TagsInput
                    size="xs"
                    w={170}
                    placeholder={
                      peer.tag_filter.length === 0 ? t('federationCard.tagFilterAll') : undefined
                    }
                    value={peer.tag_filter}
                    onChange={(value) =>
                      update.mutate({ id: peer.id, patch: { tag_filter: value } })
                    }
                    clearable
                  />
                </Table.Td>
                <Table.Td>
                  <Switch
                    checked={peer.enabled}
                    onChange={(e) =>
                      update.mutate({ id: peer.id, patch: { enabled: e.currentTarget.checked } })
                    }
                  />
                </Table.Td>
                <Table.Td>
                  <Text size="sm" c="dimmed">
                    {peer.last_synced_at
                      ? dateTime(peer.last_synced_at)
                      : t('federationCard.never')}
                  </Text>
                </Table.Td>
                <Table.Td>
                  <Text size="sm" c="dimmed">
                    {!peer.enabled
                      ? t('federationCard.paused')
                      : peer.next_sync_at
                        ? dateTime(peer.next_sync_at)
                        : t('federationCard.soon')}
                  </Text>
                </Table.Td>
                <Table.Td>
                  {peer.last_status === 'error' ? (
                    <Tooltip label={peer.last_error ?? ''} disabled={!peer.last_error} multiline maw={280}>
                      <Badge color="red" variant="light">
                        {peer.consecutive_failures > 1
                          ? t('federationCard.statusErrorCount', { count: peer.consecutive_failures })
                          : t('federationCard.statusError')}
                      </Badge>
                    </Tooltip>
                  ) : peer.last_status ? (
                    <Badge color="green" variant="light">
                      {t('federationCard.statusOk')}
                    </Badge>
                  ) : (
                    <Text size="sm" c="dimmed">
                      —
                    </Text>
                  )}
                </Table.Td>
                <Table.Td>{peer.activity_count.toLocaleString()}</Table.Td>
                <Table.Td>
                  <Group gap={4} wrap="nowrap">
                    <Tooltip label={t('federationCard.syncNow')}>
                      <ActionIcon aria-label={t('federationCard.syncNow')}
                        variant="subtle"
                        loading={syncOne.isPending && syncOne.variables === peer.id}
                        onClick={() => syncOne.mutate(peer.id)}
                      >
                        <IconRefresh size={16} />
                      </ActionIcon>
                    </Tooltip>
                    <Tooltip label={t('federationCard.replaceUrl')}>
                      <ActionIcon aria-label={t('federationCard.replaceUrl')}
                        variant="subtle"
                        onClick={() => openReplace(peer)}
                      >
                        <IconLink size={16} />
                      </ActionIcon>
                    </Tooltip>
                    <Tooltip label={t('federationCard.remove')}>
                      <ActionIcon aria-label={t('federationCard.remove')}
                        color="red"
                        variant="subtle"
                        loading={remove.isPending && remove.variables === peer.id}
                        onClick={() => {
                          if (
                            window.confirm(
                              t('federationCard.confirmRemove', {
                                label: peer.label || peer.feed_url,
                              }),
                            )
                          ) {
                            remove.mutate(peer.id);
                          }
                        }}
                      >
                        <IconTrash size={16} />
                      </ActionIcon>
                    </Tooltip>
                  </Group>
                </Table.Td>
              </Table.Tr>
            ))}
            {(peers?.length ?? 0) === 0 && (
              <Table.Tr>
                <Table.Td colSpan={9}>
                  <Text c="dimmed" ta="center" py="md">
                    {t('federationCard.noPeers')}
                  </Text>
                </Table.Td>
              </Table.Tr>
            )}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>

      <Modal
        opened={replacing !== null}
        onClose={() => setReplacing(null)}
        title={<Text fw={700}>{t('federationCard.replaceUrl')}</Text>}
        size="lg"
        centered
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (replacing) replaceUrl.mutate(replacing);
          }}
        >
          <Stack>
            <Text size="sm">
              {t('federationCard.replaceUrlBody', {
                label: replacing?.label || replacing?.feed_url,
              })}
            </Text>
            <TextInput
              label={t('federationCard.newFeedUrlLabel')}
              placeholder={t('federationCard.feedUrlPlaceholder')}
              data-autofocus
              autoComplete="off"
              value={newFeedUrl}
              onChange={(e) => {
                setNewFeedUrl(e.currentTarget.value);
                replaceUrl.reset();
              }}
              error={
                replaceUrl.error &&
                t('federationCard.replaceUrlFailed', {
                  error:
                    replaceUrl.error instanceof ApiError
                      ? replaceUrl.error.message
                      : t('common.unexpectedError'),
                })
              }
            />
            <Group justify="flex-end">
              <Button
                variant="default"
                onClick={() => setReplacing(null)}
                disabled={replaceUrl.isPending}
              >
                {t('common.cancel')}
              </Button>
              <Button type="submit" loading={replaceUrl.isPending} disabled={!newFeedUrl.trim()}>
                {t('federationCard.replaceUrl')}
              </Button>
            </Group>
          </Stack>
        </form>
      </Modal>
    </Card>
  );
}
