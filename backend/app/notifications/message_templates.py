"""Emergency message templates in Kazakh, Russian and English.

Texts are short enough for 1-3 SMS segments. Simulated messages are prefixed with [DEMO] so that a
simulated message can never be mistaken for a real alert.
NOTE: the Kazakh and Russian wording should be reviewed by native speakers / the building's safety officer
before production use.
"""
from __future__ import annotations

LANGUAGES = ("kk", "ru", "en")
DEMO_PREFIX = {"kk": "[DEMO] ", "ru": "[DEMO] ", "en": "[DEMO] "}

# key -> lang -> (title, body)
TEMPLATES: dict[str, dict[str, tuple[str, str]]] = {
    "fire_emergency": {
        "kk": ("Өрт қаупі", "ӨРТ ҚАУПІ: {building}, {floor}-қабат, {room}. Ғимараттан дереу шығыңыз. "
                            "Шығу жолы: {exit}. Лифтті пайдаланбаңыз."),
        "ru": ("Пожарная опасность", "ПОЖАРНАЯ ОПАСНОСТЬ: {building}, {floor} этаж, {room}. Немедленно покиньте "
                                     "здание. Выход: {exit}. Не пользуйтесь лифтом."),
        "en": ("Fire emergency", "FIRE EMERGENCY: {building}, floor {floor}, {room}. Leave the building now. "
                                 "Exit: {exit}. Do not use lifts."),
    },
    "evacuation": {
        "kk": ("Эвакуация", "ЭВАКУАЦИЯ: {building} ғимаратынан дереу шығыңыз. Шығу жолы: {exit}. "
                            "Лифтті пайдаланбаңыз, жиналу орнына барыңыз."),
        "ru": ("Эвакуация", "ЭВАКУАЦИЯ: немедленно покиньте здание {building}. Выход: {exit}. "
                            "Не пользуйтесь лифтом, пройдите к месту сбора."),
        "en": ("Evacuation", "EVACUATION: leave {building} now. Exit: {exit}. Do not use lifts; "
                             "go to the assembly point."),
    },
    "smoke_warning": {
        "kk": ("Түтін туралы ескерту", "ТҮТІН ТУРАЛЫ ЕСКЕРТУ: {building}, {floor}-қабат, {room}. Жағдай "
                                       "тексерілуде. Қызметкерлердің нұсқауларын орындаңыз."),
        "ru": ("Предупреждение о дыме", "ПРЕДУПРЕЖДЕНИЕ О ДЫМЕ: {building}, {floor} этаж, {room}. Ситуация "
                                        "проверяется. Следуйте указаниям персонала."),
        "en": ("Smoke warning", "SMOKE WARNING: {building}, floor {floor}, {room}. The situation is being checked. "
                                "Follow staff instructions."),
    },
    "zone_closure": {
        "kk": ("Аймақ жабық", "АЙМАҚ ЖАБЫҚ: {building}, {floor}-қабат, {room}. Бұл аймаққа кірмеңіз, "
                              "басқа жолды пайдаланыңыз."),
        "ru": ("Зона закрыта", "ЗОНА ЗАКРЫТА: {building}, {floor} этаж, {room}. Не входите в эту зону, "
                               "используйте другой маршрут."),
        "en": ("Zone closed", "ZONE CLOSED: {building}, floor {floor}, {room}. Do not enter; use another route."),
    },
    "near_warning": {
        "kk": ("Ғимарат маңында қауіп", "{building} ғимаратында төтенше жағдай. Ғимаратқа кірмеңіз, "
                                        "аймақтан аулақ болыңыз."),
        "ru": ("Опасность рядом", "Чрезвычайная ситуация в здании {building}. Не входите в здание и "
                                  "держитесь в стороне."),
        "en": ("Emergency nearby", "Emergency at {building}. Do not enter the building; keep clear of the area."),
    },
    "staff_alert": {
        "kk": ("Қызметкерлерге: расталған қауіп", "ҚЫЗМЕТКЕРЛЕРГЕ: {building}, {floor}-қабат, {room} - расталған "
                                                  "өрт қаупі ({incident}). Төтенше жағдай жоспарын іске қосыңыз."),
        "ru": ("Персоналу: подтверждённая угроза", "ДЛЯ ПЕРСОНАЛА: {building}, {floor} этаж, {room} - "
                                                   "подтверждённая пожарная опасность ({incident}). "
                                                   "Действуйте по плану ЧС."),
        "en": ("Staff alert: confirmed emergency", "STAFF ALERT: {building}, floor {floor}, {room} - confirmed fire "
                                                   "emergency ({incident}). Activate the emergency plan."),
    },
    "anomaly_warning": {
        "kk": ("AI ауытқуы (расталмаған)", "AI АУЫТҚУЫ (расталмаған): {building}, {floor}-қабат, {room} "
                                           "({incident}). Орынды тексеріңіз."),
        "ru": ("Аномалия ИИ (не подтверждена)", "АНОМАЛИЯ ИИ (не подтверждена): {building}, {floor} этаж, {room} "
                                                "({incident}). Проверьте помещение."),
        "en": ("AI anomaly (unverified)", "AI ANOMALY (unverified): {building}, floor {floor}, {room} ({incident}). "
                                          "Please check the room."),
    },
    "cancellation": {
        "kk": ("Хабарлама жойылды", "ЖОЙЫЛДЫ: {building} бойынша алдыңғы ескерту жойылды. "
                                    "Қызметкерлердің нұсқауларын күтіңіз."),
        "ru": ("Отмена оповещения", "ОТМЕНА: предыдущее оповещение по зданию {building} отменено. "
                                    "Ожидайте указаний персонала."),
        "en": ("Alert cancelled", "CANCELLED: the previous alert for {building} has been cancelled. "
                                  "Await staff instructions."),
    },
    "all_clear": {
        "kk": ("Қауіп жойылды", "ҚАУІП ЖОЙЫЛДЫ: {building} ғимаратындағы төтенше жағдай аяқталды "
                                "(растаған: {confirmed_by}). Ғимаратқа тек қызметкерлердің рұқсатымен оралыңыз."),
        "ru": ("Отбой тревоги", "ОТБОЙ ТРЕВОГИ: чрезвычайная ситуация в здании {building} завершена "
                                "(подтвердил: {confirmed_by}). Возвращайтесь только по указанию персонала."),
        "en": ("All clear", "ALL CLEAR: the emergency at {building} is over (confirmed by {confirmed_by}). "
                            "Re-enter only when staff allow."),
    },
}

MESSAGE_TYPES = tuple(TEMPLATES)
# message type -> notification level
LEVEL_OF = {"anomaly_warning": "ANOMALY_WARNING", "smoke_warning": "SENSOR_ALARM", "staff_alert": "VERIFIED_EMERGENCY",
            "fire_emergency": "EVACUATION_COMMAND", "evacuation": "EVACUATION_COMMAND",
            "zone_closure": "VERIFIED_EMERGENCY", "near_warning": "EVACUATION_COMMAND",
            "cancellation": "ALL_CLEAR", "all_clear": "ALL_CLEAR"}


class _Safe(dict):
    def __missing__(self, key):  # unknown placeholders stay readable instead of raising
        return "-"


def render(message_type: str, lang: str, ctx: dict, simulated: bool) -> dict:
    lang = lang if lang in LANGUAGES else "ru"
    if message_type == "fire_emergency" and ctx.get("room") in (None, "-"):
        message_type = "evacuation"   # no specific location known -> general evacuation wording
    title, body = TEMPLATES[message_type][lang]
    text = body.format_map(_Safe({k: v for k, v in ctx.items() if v is not None}))
    if simulated:
        text = DEMO_PREFIX[lang] + text
    return {"language": lang, "title": title, "sms": text, "push_title": ("[DEMO] " if simulated else "") + title,
            "push_body": text, "email_subject": ("[DEMO] " if simulated else "") + f"{title} - {ctx.get('building', '')}",
            "email_body": text, "sms_segments": sms_segments(text)}


def sms_segments(text: str) -> int:
    """GSM-7 text: 160 chars (153 per part); anything else (Cyrillic, Kazakh letters): UCS-2, 70 (67 per part)."""
    gsm = all(ord(c) < 128 for c in text)
    single, multi = (160, 153) if gsm else (70, 67)
    n = len(text)
    return 1 if n <= single else -(-n // multi)
