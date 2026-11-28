"""Registration through a Telegram bot — mirrors the site's apply form.

Telegram POSTs every update to the webhook view; `handle_update` advances the
user's BotSession one step and replies. The finished answers become the same
Application row the website creates, and the team gets the same group alert.
"""
import logging
import re
import threading

import requests
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import validate_email

from .models import Application, BotSession, Event
from .telegram_notify import notify_new_application_telegram

logger = logging.getLogger(__name__)

API = 'https://api.telegram.org/bot{token}/{method}'

# Uzbek mobile/landline numbers: +998 and nine more digits.
UZ_PHONE = re.compile(r'^998\d{9}$')

TEXTS = {
    'ru': {
        'pick_lang': 'Выберите язык / Tilni tanlang / Choose language',
        'ask_phone': 'Поделитесь номером телефона кнопкой ниже. Он нужен, чтобы команда могла вам позвонить, если что-то нужно уточнить (например, открыть доступ к питч-деку).\n\nНужен номер Узбекистана (+998…).',
        'share_btn': '📱 Поделиться номером',
        'phone_bad': 'Нужен номер Узбекистана в формате +998 90 123 45 67. Нажмите кнопку или введите номер.',
        'phone_foreign': 'Пожалуйста, поделитесь именно своим номером кнопкой ниже.',
        'no_event': 'Сейчас нет мероприятий с открытой регистрацией. Загляните позже!',
        'pick_event': 'Выберите мероприятие:',
        'pick_type': 'Как вы хотите участвовать?',
        'startup': '🚀 Стартап',
        'guest': '🎉 Гость',
        'ask_name': 'Как вас зовут?',
        'ask_email': 'Ваш email:',
        'email_bad': 'Похоже, email введён неверно. Попробуйте ещё раз.',
        'ask_project': 'Название вашего проекта:',
        'ask_link': 'Ссылка на питч-дек (PDF или PPT). Ссылка должна быть ПУБЛИЧНОЙ — открываться без запроса доступа. Если пока нет, нажмите «Пропустить».',
        'skip': 'Пропустить',
        'link_bad': 'Это не похоже на ссылку (https://…). Отправьте ссылку или нажмите «Пропустить».',
        'ask_pitch': 'Чем вы занимаетесь, в одном предложении?',
        'ask_company': 'Компания и ваша роль / чем занимаетесь:',
        'ask_why': 'Почему вы хотите прийти?',
        'ask_tg': 'У вас не указан username в Telegram. Отправьте ваш @username:',
        'consent': 'Я согласен(на) на фото- и видеосъёмку на мероприятии, которую PizzaPitch может публиковать на сайте и в соцсетях. Подробнее: {url}',
        'agree': '✅ Согласен(на)',
        'need_consent': 'Без согласия на фото/видео мы не можем принять заявку.',
        'full': 'К сожалению, гостевые места закончились.',
        'closed': 'Регистрация на этот формат сейчас закрыта.',
        'done': '✅ Заявка принята! Команда PizzaPitch свяжется с вами.',
        'text_only': 'Пожалуйста, ответьте текстом.',
        'restart': 'Чтобы начать заново, отправьте /start.',
    },
    'uz': {
        'pick_lang': 'Выберите язык / Tilni tanlang / Choose language',
        'ask_phone': "Quyidagi tugma orqali telefon raqamingizni yuboring. Jamoa kerak bo'lsa (masalan, pitch-dek havolasini ochish uchun) siz bilan bog'lanishi kerak.\n\nO'zbekiston raqami kerak (+998…).",
        'share_btn': '📱 Raqamni yuborish',
        'phone_bad': "O'zbekiston raqami kerak: +998 90 123 45 67. Tugmani bosing yoki raqamni kiriting.",
        'phone_foreign': "Iltimos, aynan o'zingizning raqamingizni quyidagi tugma orqali yuboring.",
        'no_event': "Hozir ro'yxatdan o'tish ochiq tadbirlar yo'q. Keyinroq qayting!",
        'pick_event': 'Tadbirni tanlang:',
        'pick_type': "Qanday ishtirok etmoqchisiz?",
        'startup': '🚀 Startap',
        'guest': '🎉 Mehmon',
        'ask_name': 'Ismingiz?',
        'ask_email': 'Email manzilingiz:',
        'email_bad': "Email noto'g'ri ko'rinadi. Qayta urinib ko'ring.",
        'ask_project': 'Loyihangiz nomi:',
        'ask_link': "Pitch-dek havolasi (PDF yoki PPT). Havola OCHIQ bo'lishi kerak — ruxsat so'ramasdan ochilsin. Hozircha yo'q bo'lsa, «O'tkazib yuborish» tugmasini bosing.",
        'skip': "O'tkazib yuborish",
        'link_bad': "Bu havolaga o'xshamaydi (https://…). Havolani yuboring yoki «O'tkazib yuborish» ni bosing.",
        'ask_pitch': "Nima bilan shug'ullanasiz? Bitta gapda yozing.",
        'ask_company': "Kompaniya va lavozimingiz / nima bilan shug'ullanasiz:",
        'ask_why': 'Nega kelmoqchisiz?',
        'ask_tg': "Telegram username ko'rsatilmagan. @username yuboring:",
        'consent': "Tadbirda PizzaPitch saytda va ijtimoiy tarmoqlarda e'lon qilishi mumkin bo'lgan foto va video tasvirga olishga roziman. Batafsil: {url}",
        'agree': '✅ Roziman',
        'need_consent': "Foto/video roziligisiz arizani qabul qila olmaymiz.",
        'full': "Afsuski, mehmonlar uchun joylar tugadi.",
        'closed': "Bu format uchun ro'yxatdan o'tish hozir yopiq.",
        'done': "✅ Ariza qabul qilindi! PizzaPitch jamoasi siz bilan bog'lanadi.",
        'text_only': 'Iltimos, matn bilan javob bering.',
        'restart': "Qaytadan boshlash uchun /start yuboring.",
    },
    'en': {
        'pick_lang': 'Выберите язык / Tilni tanlang / Choose language',
        'ask_phone': "Share your phone number with the button below. The team needs it to call you if something needs sorting out (for example, opening access to your pitch deck).\n\nAn Uzbekistan number (+998…) is required.",
        'share_btn': '📱 Share my number',
        'phone_bad': 'We need an Uzbekistan number like +998 90 123 45 67. Tap the button or type the number.',
        'phone_foreign': 'Please share your own number with the button below.',
        'no_event': 'No events are open for registration right now. Check back soon!',
        'pick_event': 'Pick an event:',
        'pick_type': 'How would you like to take part?',
        'startup': '🚀 Startup',
        'guest': '🎉 Guest',
        'ask_name': 'What is your name?',
        'ask_email': 'Your email:',
        'email_bad': "That email doesn't look right. Try again.",
        'ask_project': 'Your project name:',
        'ask_link': 'Link to your pitch deck (PDF or PPT). It must be PUBLIC — opening without an access request. If you do not have it yet, tap "Skip".',
        'skip': 'Skip',
        'link_bad': 'That does not look like a link (https://…). Send a link or tap "Skip".',
        'ask_pitch': 'What do you do, in one sentence?',
        'ask_company': 'Company and your role / what you do:',
        'ask_why': 'Why do you want to come?',
        'ask_tg': 'You have no Telegram username set. Send your @username:',
        'consent': 'I agree to appear in event photos and videos that PizzaPitch may share on its website and social media. Details: {url}',
        'agree': '✅ I agree',
        'need_consent': 'We cannot accept the application without photo/video consent.',
        'full': 'Sorry, guest spots are full.',
        'closed': 'Registration for this format is closed right now.',
        'done': '✅ Application received! The PizzaPitch team will contact you.',
        'text_only': 'Please reply with text.',
        'restart': 'Send /start to begin again.',
    },
}


def _api(method, **payload):
    token = settings.TELEGRAM_REGISTRATION_BOT_TOKEN
    if not token:
        logger.warning('Registration bot skipped: TELEGRAM_REGISTRATION_BOT_TOKEN not configured.')
        return None
    try:
        resp = requests.post(API.format(token=token, method=method), json=payload, timeout=10)
        if not resp.ok:
            logger.warning('Telegram %s failed: %s %s', method, resp.status_code, resp.text[:200])
        return resp
    except requests.RequestException:
        logger.exception('Telegram %s request failed', method)
        return None


def _send(chat_id, text, markup=None):
    payload = {'chat_id': chat_id, 'text': text, 'disable_web_page_preview': True}
    if markup is not None:
        payload['reply_markup'] = markup
    _api('sendMessage', **payload)


def _inline(rows):
    """rows: list of rows of (label, callback_data)."""
    return {'inline_keyboard': [[{'text': t, 'callback_data': d} for t, d in row] for row in rows]}


def _t(session, key, **kw):
    text = TEXTS[session.lang][key]
    return text.format(**kw) if kw else text


def _normalize_phone(raw):
    digits = re.sub(r'\D', '', raw or '')
    if len(digits) == 9:  # local format without country code
        digits = '998' + digits
    return f'+{digits}' if UZ_PHONE.match(digits) else None


def _open_events():
    return [
        e for e in Event.objects.filter(is_active=True).order_by('date', 'time')
        if e.startup_registration_open or e.guest_registration_open
    ]


# ── steps ──────────────────────────────────────────────────────────────────

def _ask_phone(session, chat_id):
    session.step = 'phone'
    session.save()
    markup = {
        'keyboard': [[{'text': _t(session, 'share_btn'), 'request_contact': True}]],
        'resize_keyboard': True, 'one_time_keyboard': True,
    }
    _send(chat_id, _t(session, 'ask_phone'), markup)


def _ask_event(session, chat_id):
    events = _open_events()
    remove_kb = {'remove_keyboard': True}
    if not events:
        _send(chat_id, _t(session, 'no_event'), remove_kb)
        session.step = 'lang'
        session.save()
        return
    if len(events) == 1:
        session.data['event_id'] = events[0].id
        _ask_type(session, chat_id, events[0])
        return
    session.step = 'event'
    session.save()
    _send(chat_id, _t(session, 'pick_event'), remove_kb)
    rows = [[(e.tagline or e.title, f'ev:{e.id}')] for e in events]
    _send(chat_id, '👇', _inline(rows))


def _ask_type(session, chat_id, event):
    buttons = []
    if event.startup_registration_open:
        buttons.append((_t(session, 'startup'), 'type:startup'))
    if event.guest_registration_open:
        buttons.append((_t(session, 'guest'), 'type:guest'))
    session.step = 'type'
    session.save()
    _send(chat_id, f'🎟️ {event.title}\n\n{_t(session, "pick_type")}', _inline([buttons]))


def _ask_consent(session, chat_id):
    session.step = 'consent'
    session.save()
    url = f'{settings.SITE_URL}/consent/'
    _send(chat_id, _t(session, 'consent', url=url), _inline([[(_t(session, 'agree'), 'consent:yes')]]))


def _after_type_questions(session, chat_id):
    """Telegram handle comes for free from the account; only ask if missing."""
    if session.data.get('telegram'):
        _ask_consent(session, chat_id)
    else:
        session.step = 'tg'
        session.save()
        _send(chat_id, _t(session, 'ask_tg'))


def _finish(session, chat_id):
    d = session.data
    event = Event.objects.filter(pk=d.get('event_id'), is_active=True).first()
    kind = d.get('type')
    if event is None:
        _send(chat_id, _t(session, 'no_event'))
        return
    if (kind == Application.STARTUP and not event.startup_registration_open) or (
        kind == Application.GUEST and not event.guest_registration_open
    ):
        _send(chat_id, _t(session, 'closed'))
        return
    if kind == Application.GUEST:
        taken = Application.objects.filter(event=event, applicant_type=Application.GUEST).exclude(
            status=Application.STATUS_REJECTED,
        ).count()
        if taken >= event.guest_cap:
            _send(chat_id, _t(session, 'full'))
            session.step = 'lang'
            session.save()
            return

    application = Application.objects.create(
        event=event,
        applicant_type=kind,
        name=d.get('name', ''),
        email=d.get('email', ''),
        phone=d.get('phone', ''),
        telegram=d.get('telegram', ''),
        project=d.get('project', ''),
        link=d.get('link', ''),
        pitch=d.get('pitch', ''),
        company=d.get('company', ''),
        why=d.get('why', ''),
        photo_consent=True,
    )
    threading.Thread(target=notify_new_application_telegram, args=(application,), daemon=True).start()
    session.step = 'done'
    session.data = {'phone': d.get('phone', ''), 'telegram': d.get('telegram', '')}
    session.save()
    _send(chat_id, _t(session, 'done') + '\n\n' + _t(session, 'restart'), {'remove_keyboard': True})


# ── update handling ────────────────────────────────────────────────────────

def handle_update(update):
    if 'callback_query' in update:
        cq = update['callback_query']
        _api('answerCallbackQuery', callback_query_id=cq['id'])
        msg = cq.get('message') or {}
        chat = msg.get('chat') or {}
        if chat.get('type') != 'private':
            return
        _on_input(chat['id'], cq.get('from', {}), callback=cq.get('data', ''))
        return

    msg = update.get('message')
    if not msg or msg.get('chat', {}).get('type') != 'private':
        return
    _on_input(
        msg['chat']['id'], msg.get('from', {}),
        text=(msg.get('text') or '').strip(), contact=msg.get('contact'),
    )


def _on_input(chat_id, user, text='', contact=None, callback=None):
    session, _created = BotSession.objects.get_or_create(chat_id=chat_id)

    if text.startswith('/start'):
        phone, tg = session.data.get('phone', ''), session.data.get('telegram', '')
        session.data = {'phone': phone, 'telegram': tg}
        session.step = 'lang'
        session.save()
        _send(chat_id, TEXTS['ru']['pick_lang'], _inline([[('🇷🇺 Русский', 'lang:ru'), ("🇺🇿 O'zbekcha", 'lang:uz'), ('🇬🇧 English', 'lang:en')]]))
        return

    if callback and callback.startswith('lang:'):
        lang = callback.split(':', 1)[1]
        if lang in TEXTS:
            session.lang = lang
            username = user.get('username')
            if username and not session.data.get('telegram'):
                session.data['telegram'] = f'@{username}'
            session.save()
            if session.data.get('phone'):
                _ask_event(session, chat_id)
            else:
                _ask_phone(session, chat_id)
        return

    step = session.step

    if step == 'phone':
        if contact:
            if contact.get('user_id') != user.get('id'):
                _send(chat_id, _t(session, 'phone_foreign'))
                return
            phone = _normalize_phone(contact.get('phone_number'))
        else:
            phone = _normalize_phone(text)
        if not phone:
            _send(chat_id, _t(session, 'phone_bad'))
            return
        session.data['phone'] = phone
        session.save()
        _ask_event(session, chat_id)
        return

    if step == 'event' and callback and callback.startswith('ev:'):
        event = Event.objects.filter(pk=callback[3:], is_active=True).first()
        if event:
            session.data['event_id'] = event.id
            _ask_type(session, chat_id, event)
        return

    if step == 'type' and callback and callback.startswith('type:'):
        kind = callback.split(':', 1)[1]
        if kind in (Application.STARTUP, Application.GUEST):
            session.data['type'] = kind
            session.step = 'name'
            session.save()
            _send(chat_id, _t(session, 'ask_name'))
        return

    if step == 'consent':
        if callback == 'consent:yes':
            _finish(session, chat_id)
        elif text:
            _send(chat_id, _t(session, 'need_consent'))
        return

    if step == 'link' and callback == 'skip':
        session.data['link'] = ''
        session.step = 'pitch'
        session.save()
        _send(chat_id, _t(session, 'ask_pitch'))
        return

    # Everything below is a free-text answer.
    if not text:
        if step in ('name', 'email', 'project', 'link', 'pitch', 'company', 'why', 'tg'):
            _send(chat_id, _t(session, 'text_only'))
        else:
            _send(chat_id, _t(session, 'restart'))
        return

    kind = session.data.get('type')
    if step == 'name':
        session.data['name'] = text[:150]
        session.step = 'email'
        session.save()
        _send(chat_id, _t(session, 'ask_email'))
    elif step == 'email':
        try:
            validate_email(text)
        except ValidationError:
            _send(chat_id, _t(session, 'email_bad'))
            return
        session.data['email'] = text
        if kind == Application.STARTUP:
            session.step = 'project'
            session.save()
            _send(chat_id, _t(session, 'ask_project'))
        else:
            session.step = 'company'
            session.save()
            _send(chat_id, _t(session, 'ask_company'))
    elif step == 'project':
        session.data['project'] = text[:150]
        session.step = 'link'
        session.save()
        _send(chat_id, _t(session, 'ask_link'), _inline([[(_t(session, 'skip'), 'skip')]]))
    elif step == 'link':
        if not re.match(r'^https?://\S+$', text, re.I):
            _send(chat_id, _t(session, 'link_bad'), _inline([[(_t(session, 'skip'), 'skip')]]))
            return
        session.data['link'] = text[:300]
        session.step = 'pitch'
        session.save()
        _send(chat_id, _t(session, 'ask_pitch'))
    elif step == 'pitch':
        session.data['pitch'] = text
        session.save()
        _after_type_questions(session, chat_id)
    elif step == 'company':
        session.data['company'] = text[:150]
        session.step = 'why'
        session.save()
        _send(chat_id, _t(session, 'ask_why'))
    elif step == 'why':
        session.data['why'] = text
        session.save()
        _after_type_questions(session, chat_id)
    elif step == 'tg':
        session.data['telegram'] = text[:100] if text.startswith('@') else f'@{text[:99]}'
        session.save()
        _ask_consent(session, chat_id)
    else:
        _send(chat_id, _t(session, 'restart'))
