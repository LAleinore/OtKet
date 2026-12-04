import { create } from 'zustand';
import { ADV } from './advanced';
import en, { type Dict, type DictKey } from './en';
import kk from './kk';
import ru from './ru';

// Kazakh (kk) is partial: missing keys fall back to English.
export const LOCALES: { code: string; label: string; dict: Partial<Dict> }[] = [
  { code: 'en', label: 'English', dict: en },
  { code: 'ru', label: 'Русский', dict: ru },
  { code: 'kk', label: 'Қазақша', dict: kk },
];

const KEY = 'fg360.locale';
const initial = (() => {
  try {
    return localStorage.getItem(KEY) ?? 'en';
  } catch {
    return 'en';
  }
})();

export const useLocale = create<{ locale: string; setLocale: (l: string) => void }>((set) => ({
  locale: LOCALES.some((l) => l.code === initial) ? initial : 'en',
  setLocale: (locale) => {
    try {
      localStorage.setItem(KEY, locale);
    } catch {
      /* ignore */
    }
    document.documentElement.lang = locale;
    set({ locale });
  },
}));

export function useT() {
  const locale = useLocale((s) => s.locale);
  const dict = (LOCALES.find((l) => l.code === locale)?.dict ?? en) as Record<string, string>;
  const adv = (ADV[locale] ?? {}) as Record<string, string>;
  const advEn = ADV.en as Record<string, string>;
  // Optional `{name}` placeholders: t('des.blocking', { n: 3 }).
  return (key: DictKey | string, vars?: Record<string, string | number>): string => {
    const s = dict[key] ?? adv[key] ?? (en as Record<string, string>)[key] ?? advEn[key] ?? key;
    return vars ? s.replace(/\{(\w+)\}/g, (m, k: string) => (k in vars ? String(vars[k]) : m)) : s;
  };
}

export type TFn = ReturnType<typeof useT>;
