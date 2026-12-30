import { DatesProvider } from '@mantine/dates';
import 'dayjs/locale/es';
import 'dayjs/locale/fr';
import 'dayjs/locale/tl-ph';
import 'dayjs/locale/vi';
import 'dayjs/locale/zh-cn';
import 'dayjs/locale/zh-tw';
import type { ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { useDateTimeFormat } from '../lib/useDateTimeFormat';

// Our language codes, where dayjs names them differently.
const DAYJS_LOCALES: Record<string, string> = {
  'zh-Hans': 'zh-cn',
  'zh-Hant': 'zh-tw',
  tl: 'tl-ph',
};

/** Calendars in the reader's language. Weeks start on Sunday where dates are
 * written month first (the US), and on Monday everywhere else. */
export function CalendarSettings({ children }: { children: ReactNode }) {
  const { i18n } = useTranslation();
  const { dateFormat } = useDateTimeFormat();
  const language = i18n.resolvedLanguage ?? 'en';
  return (
    <DatesProvider
      settings={{
        locale: DAYJS_LOCALES[language] ?? language,
        firstDayOfWeek: dateFormat === 'MM/DD/YYYY' ? 0 : 1,
      }}
    >
      {children}
    </DatesProvider>
  );
}
