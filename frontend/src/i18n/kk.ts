import type { Dict } from './en';

// Partial Kazakh translation of the core UI (missing keys fall back to English).
// Should be reviewed by a native speaker before production use.
const kk: Partial<Dict> = {
  'nav.overview': 'Шолу',
  'nav.building': 'Ғимарат мониторингі',
  'nav.ai': 'ЖИ талдау орталығы',
  'nav.sensors': 'Датчиктер',
  'nav.emergency': 'Төтенше жағдайлар орталығы',
  'nav.incidents': 'Оқиғалар тарихы',
  'nav.analytics': 'Талдау және есептер',
  'nav.settings': 'Баптаулар',
  'nav.section.monitor': 'Мониторинг',
  'nav.section.respond': 'Әрекет ету',
  'nav.section.insight': 'Талдау',
  'top.demo': 'ДЕМО БАСТАУ',
  'top.demoMode': 'ДЕМО РЕЖИМІ',
  'top.signIn': 'Кіру',
  'top.signOut': 'Шығу',
  'status.NORMAL': 'Қалыпты',
  'status.WARNING': 'Ескерту',
  'status.CRITICAL': 'Қауіпті',
  'status.SENSOR_FAULT': 'Датчик ақауы',
  'status.EMERGENCY': 'Төтенше жағдай',
  'status.OFFLINE': 'Желіден тыс',
  'login.title': 'FireGuard 360 жүйесіне кіру',
  'login.username': 'Пайдаланушы аты',
  'login.password': 'Құпиясөз',
  'login.submit': 'Кіру',
};
export default kk;
