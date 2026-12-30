import {
  ActionIcon,
  Autocomplete,
  Badge,
  Button,
  Card,
  Group,
  MultiSelect,
  PasswordInput,
  Select,
  Stack,
  Text,
  TextInput,
  Title,
} from '@mantine/core';
import { useForm } from '@mantine/form';
import { IconTrash } from '@tabler/icons-react';
import { notifications } from '@mantine/notifications';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { api, ApiError } from '../api/client';
import { useInstitutionOptions, usePositionOptions } from '../api/meta';
import { LANGUAGES, type School, type StatsSummary, type User, type UserRole } from '../api/types';
import { useAuth } from '../auth/AuthContext';
import { OrcidLink } from '../components/OrcidLink';
import { RolesEditor } from '../components/RolesEditor';
import { VenuePicker } from '../components/VenuePicker';
import type { TimeFormat } from '../lib/time';
import { useDateTimeFormat } from '../lib/useDateTimeFormat';

export function ProfilePage() {
  const { t } = useTranslation();
  const { user, refresh } = useAuth();
  const { communityTimeFormat } = useDateTimeFormat();
  const queryClient = useQueryClient();
  const [newSchoolId, setNewSchoolId] = useState<number | null>(null);
  const positionOptions = usePositionOptions();
  const institutionOptions = useInstitutionOptions();

  const { data: myStats } = useQuery({
    queryKey: ['stats', 'mine', user?.id],
    queryFn: async () => {
      const visits = await api.get<{ total: number }>('/api/visits', {
        author_id: user!.id,
        page_size: 1,
      });
      return visits.total;
    },
    enabled: !!user,
  });
  const { data: community } = useQuery({
    queryKey: ['stats', 'summary'],
    queryFn: () => api.get<StatsSummary>('/api/stats/summary'),
  });
  const { data: schools = [] } = useQuery({
    queryKey: ['users', 'me', 'schools'],
    queryFn: () => api.get<School[]>('/api/users/me/schools'),
    enabled: !!user,
  });

  const profileForm = useForm({
    initialValues: {
      name: user?.name ?? '',
      affiliation: user?.affiliation ?? '',
      position: user?.position ?? '',
      orcid: user?.orcid ?? '',
      languages_spoken: user?.languages_spoken ?? [],
      roles: user?.roles ?? [],
      time_format: (user?.time_format ?? 'community') as TimeFormat | 'community',
    },
    validate: { name: (v) => (v.trim().length > 0 ? null : t('profile.validation.nameRequired')) },
  });

  const passwordForm = useForm({
    initialValues: { current_password: '', new_password: '' },
    validate: {
      current_password: (v) => (v ? null : t('profile.validation.currentPasswordRequired')),
      new_password: (v) => (v.length >= 8 ? null : t('profile.validation.passwordMin')),
    },
  });

  const saveProfile = useMutation({
    mutationFn: (values: {
      name: string;
      affiliation: string;
      position: string;
      orcid: string;
      languages_spoken: string[];
      roles: UserRole[];
      time_format: TimeFormat | 'community';
    }) =>
      api.patch<User>('/api/users/me', {
        name: values.name.trim(),
        affiliation: values.affiliation.trim(),
        position: values.position.trim(),
        orcid: values.orcid.trim(),
        languages_spoken: values.languages_spoken,
        time_format: values.time_format === 'community' ? null : values.time_format,
        // Drop blank rows and trim; the backend cleans again defensively.
        roles: values.roles
          .map((r) => ({
            title: r.title.trim(),
            organization: (r.organization ?? '').trim() || null,
          }))
          .filter((r) => r.title.length > 0),
      }),
    onSuccess: async () => {
      await refresh();
      notifications.show({ message: t('profile.profileUpdated') });
    },
    onError: (e) => {
      notifications.show({
        color: 'red',
        message: e instanceof ApiError ? e.message : t('common.unexpectedError'),
      });
    },
  });

  const changePassword = useMutation({
    mutationFn: (values: { current_password: string; new_password: string }) =>
      api.patch<User>('/api/users/me', values),
    onSuccess: () => {
      passwordForm.reset();
      notifications.show({ message: t('profile.passwordChanged') });
    },
    onError: (e) => {
      notifications.show({
        color: 'red',
        title: t('profile.couldNotChangePassword'),
        message: e instanceof ApiError ? e.message : t('profile.unexpectedError'),
      });
    },
  });

  const addSchool = useMutation({
    mutationFn: (venueId: number) =>
      api.post<School>('/api/users/me/schools', { venue_id: venueId }),
    onSuccess: () => {
      setNewSchoolId(null);
      queryClient.invalidateQueries({ queryKey: ['users', 'me', 'schools'] });
    },
    onError: (e) => {
      notifications.show({
        color: 'red',
        title: t('profile.couldNotAddSchool'),
        message: e instanceof ApiError ? e.message : t('profile.unexpectedError'),
      });
    },
  });

  const removeSchool = useMutation({
    mutationFn: (schoolId: number) => api.delete(`/api/users/me/schools/${schoolId}`),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['users', 'me', 'schools'] });
    },
  });

  if (!user) return null;

  return (
    <Stack maw={640} mx="auto">
      <Title order={2}>{t('profile.title')}</Title>

      <Group grow>
        <Card withBorder p="md">
          <Text size="xs" c="dimmed" tt="uppercase" fw={600}>
            {t('profile.yourVisits')}
          </Text>
          <Text fz={28} fw={700}>
            {myStats ?? '—'}
          </Text>
        </Card>
        <Card withBorder p="md">
          <Text size="xs" c="dimmed" tt="uppercase" fw={600}>
            {t('profile.communityVisits')}
          </Text>
          <Text fz={28} fw={700}>
            {community?.total_visits ?? '—'}
          </Text>
        </Card>
      </Group>

      <Card withBorder p="lg">
        <form onSubmit={profileForm.onSubmit((values) => saveProfile.mutate(values))}>
          <Stack>
            <TextInput label={t('profile.emailLabel')} value={user.email} disabled />
            <TextInput label={t('profile.fullNameLabel')} {...profileForm.getInputProps('name')} />
            <Autocomplete
              label={t('profile.affiliationLabel')}
              placeholder={t('profile.affiliationPlaceholder')}
              data={institutionOptions}
              {...profileForm.getInputProps('affiliation')}
            />
            <Autocomplete
              label={t('profile.positionLabel')}
              placeholder={t('profile.positionPlaceholder')}
              data={positionOptions}
              {...profileForm.getInputProps('position')}
            />
            <TextInput
              label={t('profile.orcidLabel')}
              description={t('profile.orcidDescription')}
              placeholder="0000-0000-0000-0000"
              {...profileForm.getInputProps('orcid')}
            />
            {user.orcid && (
              <Text size="sm" c="dimmed">
                {t('profile.orcidLinkedPrefix')} <OrcidLink orcid={user.orcid} />
              </Text>
            )}
            <MultiSelect
              label={t('profile.languagesLabel')}
              placeholder={t('profile.languagesPlaceholder')}
              searchable
              clearable
              data={LANGUAGES}
              {...profileForm.getInputProps('languages_spoken')}
            />
            <Select
              label={t('timeFormat.profileLabel')}
              data={[
                {
                  value: 'community',
                  label: t('timeFormat.communityDefault', {
                    format: t(`timeFormat.${communityTimeFormat}`),
                  }),
                },
                { value: '24h', label: t('timeFormat.24h') },
                { value: '12h', label: t('timeFormat.12h') },
              ]}
              allowDeselect={false}
              {...profileForm.getInputProps('time_format')}
            />
            <div>
              <Text size="sm" fw={500}>
                {t('profile.rolesLabel')}
              </Text>
              <Text size="xs" c="dimmed" mb="xs">
                {t('profile.rolesDescription')}
              </Text>
              <RolesEditor
                value={profileForm.values.roles}
                onChange={(roles) => profileForm.setFieldValue('roles', roles)}
                titleOptions={positionOptions}
                organizationOptions={institutionOptions}
              />
            </div>
            <Group justify="flex-end">
              <Button type="submit" loading={saveProfile.isPending}>
                {t('profile.saveProfile')}
              </Button>
            </Group>
          </Stack>
        </form>
      </Card>

      <Card withBorder p="lg">
        <Stack gap="sm">
          <div>
            <Title order={4}>{t('profile.schoolsTitle')}</Title>
            <Text size="sm" c="dimmed">
              {t('profile.schoolsDescription')}
            </Text>
          </div>
          {schools.length > 0 && (
            <Group gap={6}>
              {schools.map((school) => (
                <Badge
                  key={school.id}
                  variant="light"
                  size="lg"
                  rightSection={
                    <ActionIcon
                      size="xs"
                      color="gray"
                      variant="transparent"
                      aria-label={t('profile.removeSchoolAria', { name: school.venue.name })}
                      onClick={() => removeSchool.mutate(school.id)}
                    >
                      <IconTrash size={12} />
                    </ActionIcon>
                  }
                >
                  {school.venue.name}
                  {school.venue.city ? ` — ${school.venue.city}` : ''}
                </Badge>
              ))}
            </Group>
          )}
          <Group align="flex-end">
            <div style={{ flex: 1 }}>
              <VenuePicker value={newSchoolId} onChange={setNewSchoolId} educationalOnly />
            </div>
            <Button
              disabled={newSchoolId === null}
              loading={addSchool.isPending}
              onClick={() => newSchoolId !== null && addSchool.mutate(newSchoolId)}
            >
              {t('profile.add')}
            </Button>
          </Group>
        </Stack>
      </Card>

      <Card withBorder p="lg">
        <form onSubmit={passwordForm.onSubmit((values) => changePassword.mutate(values))}>
          <Stack>
            <Title order={4}>{t('profile.changePassword')}</Title>
            <PasswordInput
              label={t('profile.currentPasswordLabel')}
              autoComplete="current-password"
              {...passwordForm.getInputProps('current_password')}
            />
            <PasswordInput
              label={t('profile.newPasswordLabel')}
              autoComplete="new-password"
              {...passwordForm.getInputProps('new_password')}
            />
            <Group justify="flex-end">
              <Button type="submit" loading={changePassword.isPending}>
                {t('profile.changePassword')}
              </Button>
            </Group>
          </Stack>
        </form>
      </Card>
    </Stack>
  );
}
