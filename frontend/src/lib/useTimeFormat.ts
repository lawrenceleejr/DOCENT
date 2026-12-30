import { useQuery } from '@tanstack/react-query';
import { api } from '../api/client';
import type { AuthConfig } from '../api/types';
import { useAuth } from '../auth/AuthContext';
import { formatTime, type TimeFormat } from './time';

/** The clock to show times in: the member's own choice, else the community's
 * default (#90). */
export function useTimeFormat() {
  const { user } = useAuth();
  const { data: config } = useQuery({
    queryKey: ['auth', 'config'],
    queryFn: () => api.get<AuthConfig>('/api/auth/config'),
    staleTime: 5 * 60 * 1000,
  });
  const communityFormat: TimeFormat = config?.time_format ?? '24h';
  const format = user?.time_format ?? communityFormat;
  return {
    format,
    communityFormat,
    /** A stored time of day, "HH:MM" or "HH:MM:SS". */
    time: (value: string) => formatTime(value, format),
    /** A timestamp, as a local date and time. */
    dateTime: (value: string | Date) =>
      new Date(value).toLocaleString(undefined, { hourCycle: format === '12h' ? 'h12' : 'h23' }),
  };
}
