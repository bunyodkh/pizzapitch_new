"""Registration through a Telegram bot — mirrors the site's apply form.

Telegram POSTs every update to the webhook view; `handle_update` advances the
user's BotSession one step and replies. The finished answers become the same
Application row the website creates, and the team gets the same group alert.
"""
import logging
import re
import threading

import html

import requests
from django.conf import settings
from django.utils import translation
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
        'register_btn': '✅ Зарегистрироваться',
        'when': 'Когда',
        'where': 'Где',
        'price': 'Участие',
        'startup_word': 'стартап',
        'guest_word': 'гость',
        'free': 'бесплатно',
        'already': 'Вы уже подали заявку на это мероприятие ({kind}). Команда свяжется с вами.',
        'events_intro': 'Открытые мероприятия 👇 Нажмите «Зарегистрироваться» под нужным.',
        'profile_hdr': '👤 Ваш профиль',
        'f_name': 'Имя', 'f_email': 'Email', 'f_phone': 'Телефон', 'f_tg': 'Telegram',
        'profile_hint': 'Нажмите, чтобы изменить:',
        'btn_profile': '👤 Мой профиль',
        'btn_events': '📅 Мероприятия',
        'btn_lang': '🌐 Язык',
        'saved': '✅ Сохранено.',
        'ask_name_new': 'Давайте познакомимся. Как вас зовут?',
        'edit_name': 'Ваше имя: {v}\n\nЧтобы изменить, отправьте новое имя.',
        'edit_email': 'Ваш email: {v}\n\nЧтобы изменить, отправьте новый email.',
        'edit_tg': 'Ваш Telegram: {v}\n\nЧтобы изменить, отправьте новый @username.',
        'edit_phone': 'Ваш телефон: {v}\n\nЧтобы изменить, нажмите «Поделиться номером» ниже.',
        'cancel': '↩️ Отмена',
        'use_tg': '✅ Использовать {u}',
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
        'register_btn': "✅ Ro'yxatdan o'tish",
        'when': 'Qachon',
        'where': 'Qayerda',
        'price': 'Ishtirok',
        'startup_word': 'startap',
        'guest_word': 'mehmon',
        'free': 'bepul',
        'already': "Siz bu tadbirga allaqachon ariza topshirgansiz ({kind}). Jamoa siz bilan bog'lanadi.",
        'events_intro': "Ochiq tadbirlar 👇 Kerakli tadbir ostidagi «Ro'yxatdan o'tish» tugmasini bosing.",
        'profile_hdr': '👤 Profilingiz',
        'f_name': 'Ism', 'f_email': 'Email', 'f_phone': 'Telefon', 'f_tg': 'Telegram',
        'profile_hint': "O'zgartirish uchun bosing:",
        'btn_profile': '👤 Mening profilim',
        'btn_events': '📅 Tadbirlar',
        'btn_lang': '🌐 Til',
        'saved': '✅ Saqlandi.',
        'ask_name_new': 'Tanishib olaylik. Ismingiz?',
        'edit_name': "Ismingiz: {v}\n\nO'zgartirish uchun yangi ismni yuboring.",
        'edit_email': "Emailingiz: {v}\n\nO'zgartirish uchun yangi emailni yuboring.",
        'edit_tg': "Telegramingiz: {v}\n\nO'zgartirish uchun yangi @username yuboring.",
        'edit_phone': "Telefoningiz: {v}\n\nO'zgartirish uchun pastdagi «Raqamni yuborish» tugmasini bosing.",
        'cancel': '↩️ Bekor qilish',
        'use_tg': '✅ {u} ni ishlatish',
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
        'register_btn': '✅ Register',
        'when': 'When',
        'where': 'Where',
        'price': 'Price',
        'startup_word': 'startup',
        'guest_word': 'guest',
        'free': 'free',
        'already': 'You have already applied to this event ({kind}). The team will contact you.',
        'events_intro': 'Open events 👇 Tap "Register" under the one you want.',
        'profile_hdr': '👤 Your profile',
        'f_name': 'Name', 'f_email': 'Email', 'f_phone': 'Phone', 'f_tg': 'Telegram',
        'profile_hint': 'Tap to change:',
        'btn_profile': '👤 My profile',
        'btn_events': '📅 Events',
        'btn_lang': '🌐 Language',
        'saved': '✅ Saved.',
        'ask_name_new': "Let's get acquainted. What is your name?",
        'edit_name': 'Your name: {v}\n\nTo change it, send a new name.',
        'edit_email': 'Your email: {v}\n\nTo change it, send a new email.',
        'edit_tg': 'Your Telegram: {v}\n\nTo change it, send a new @username.',
        'edit_phone': 'Your phone: {v}\n\nTo change it, tap "Share my number" below.',
        'cancel': '↩️ Cancel',
        'use_tg': '✅ Use {u}',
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
    keyboard = [[{'text': _t(session, 'share_btn'), 'request_contact': True}]]
    if session.data.get('edit') and session.data.get('phone'):
        # Changing an existing number: show the current one and allow backing out.
        keyboard.append([{'text': _t(session, 'cancel')}])
        text = _t(session, 'edit_phone', v=session.data['phone'])
    else:
        text = _t(session, 'ask_phone')
    _send(chat_id, text, {'keyboard': keyboard, 'resize_keyboard': True, 'one_time_keyboard': True})


PROFILE_KEYS = ('phone', 'name', 'email', 'telegram', 'lang_set')

LANG_PICKER = _inline([[('🇷🇺 Русский', 'lang:ru'), ("🇺🇿 O'zbekcha", 'lang:uz'), ('🇬🇧 English', 'lang:en')]])


def _menu(session):
    """Always-visible buttons under the input field: no need to remember commands."""
    return {
        'keyboard': [[{'text': _t(session, 'btn_events')}, {'text': _t(session, 'btn_profile')}]],
        'resize_keyboard': True, 'is_persistent': True,
    }


# Menu button labels in every language -> the action they trigger.
MENU_ACTIONS = {}
for _lang_texts in TEXTS.values():
    MENU_ACTIONS[_lang_texts['btn_events']] = 'events'
    MENU_ACTIONS[_lang_texts['btn_profile']] = 'profile'


def _react(chat_id, message_id, emoji):
    """Put an emoji reaction on a user's message (cheap, friendly feedback)."""
    if message_id:
        _api('setMessageReaction', chat_id=chat_id, message_id=message_id,
             reaction=[{'type': 'emoji', 'emoji': emoji}])


def _ack(chat_id, message_id, text):
    """Replace a question that had buttons with the chosen answer, so the chat stays tidy."""
    if message_id:
        _api('editMessageText', chat_id=chat_id, message_id=message_id, text=text,
             reply_markup={'inline_keyboard': []})


def _accept(session, chat_id, message_id):
    session.data['last_msg'] = message_id
    _react(chat_id, message_id, '👍')


def _show_profile(session, chat_id):
    d = session.data
    dash = '—'
    text = (
        f'{_t(session, "profile_hdr")}\n\n'
        f'{_t(session, "f_name")}: {d.get("name") or dash}\n'
        f'{_t(session, "f_email")}: {d.get("email") or dash}\n'
        f'{_t(session, "f_phone")}: {d.get("phone") or dash}\n'
        f'{_t(session, "f_tg")}: {d.get("telegram") or dash}\n\n'
        f'{_t(session, "profile_hint")}'
    )
    markup = _inline([
        [(_t(session, 'f_name'), 'edit:name'), (_t(session, 'f_email'), 'edit:email')],
        [(_t(session, 'f_phone'), 'edit:phone'), (_t(session, 'f_tg'), 'edit:tg')],
        [(_t(session, 'btn_lang'), 'edit:lang'), (_t(session, 'btn_events'), 'events')],
    ])
    _send(chat_id, text, markup)


def _continue(session, chat_id):
    """Ask for whatever profile detail is still missing; once complete, show events."""
    d = session.data
    if not d.get('lang_set'):
        session.step = 'lang'
        session.save()
        _send(chat_id, TEXTS['ru']['pick_lang'], LANG_PICKER)
    elif not d.get('phone'):
        _ask_phone(session, chat_id)
    elif not d.get('name'):
        session.step = 'p_name'
        session.save()
        _send(chat_id, _t(session, 'ask_name_new'))
    elif not d.get('email'):
        session.step = 'p_email'
        session.save()
        _send(chat_id, _t(session, 'ask_email'))
    elif not d.get('telegram'):
        session.step = 'p_tg'
        session.save()
        _send(chat_id, _t(session, 'ask_tg'))
    else:
        _ask_event(session, chat_id)


def _saved(session, chat_id):
    """After a profile field is saved: back to the profile if it was an edit, else keep onboarding."""
    editing = session.data.pop('edit', False)
    session.save()
    if editing:
        _send(chat_id, _t(session, 'saved'), _menu(session))
        _show_profile(session, chat_id)
    else:
        _continue(session, chat_id)


def _begin_questions(session, chat_id):
    """Event-specific questions only: who they are is already in the profile."""
    if session.data.get('type') == Application.STARTUP:
        session.step = 'project'
        session.save()
        _send(chat_id, _t(session, 'ask_project'))
    else:
        session.step = 'company'
        session.save()
        _send(chat_id, _t(session, 'ask_company'))


def _event_card(event, lang):
    """Caption for an event card, in the user's language (fields are modeltranslated)."""
    T = TEXTS[lang]
    with translation.override(lang):
        title = event.title
        tagline = event.tagline
        description = event.description
        place = event.place
        city = event.city
    lines = [f'<b>{html.escape(title)}</b>']
    if tagline:
        lines.append(f'<i>{html.escape(tagline)}</i>')
    lines.append('')
    lines.append(f'📅 <b>{T["when"]}:</b> {event.date:%d.%m.%Y}, {event.time:%H:%M}')
    where = html.escape(', '.join(x for x in (place, city) if x))
    if event.location_url:
        where = f'<a href="{html.escape(event.location_url)}">{where}</a>'
    lines.append(f'📍 <b>{T["where"]}:</b> {where}')
    prices = []
    if event.startup_registration_open:
        prices.append(f'{T["startup_word"]}: ' + (f'{event.startup_price:.0f} {event.currency}' if event.startup_price > 0 else T['free']))
    if event.guest_registration_open:
        prices.append(f'{T["guest_word"]}: ' + (f'{event.guest_price:.0f} {event.currency}' if event.guest_price > 0 else T['free']))
    if prices:
        lines.append(f'💰 <b>{T["price"]}:</b> ' + ' · '.join(prices))
    if description:
        short = description.strip()
        if len(short) > 350:
            short = short[:350].rsplit(' ', 1)[0] + '…'
        lines.append('')
        lines.append(html.escape(short))
    return '\n'.join(lines)


def _send_event_card(chat_id, event, session):
    caption = _event_card(event, session.lang)
    markup = _inline([[(_t(session, 'register_btn'), f'ev:{event.id}')]])
    if event.hero_photo:
        resp = _api(
            'sendPhoto', chat_id=chat_id, photo=settings.SITE_URL + event.hero_photo.url,
            caption=caption[:1024], parse_mode='HTML', reply_markup=markup,
        )
        if resp is not None and resp.ok:
            return
    # No photo, or Telegram couldn't fetch it — fall back to plain text.
    _api(
        'sendMessage', chat_id=chat_id, text=caption, parse_mode='HTML',
        disable_web_page_preview=True, reply_markup=markup,
    )


def _ask_event(session, chat_id):
    """Always show the event card(s), even for a single event, so the user knows
    exactly what they're registering for before any question is asked."""
    events = _open_events()
    if not events:
        _send(chat_id, _t(session, 'no_event'), _menu(session))
        session.step = 'lang'
        session.save()
        return
    session.step = 'event'
    session.save()
    _send(chat_id, _t(session, 'events_intro'), _menu(session))
    for event in events:
        _send_event_card(chat_id, event, session)


def _already_applied(session, chat_id, event, kind):
    """Tell the user (and return True) if this phone already has a live application for the event."""
    phone = session.data.get('phone')
    if not phone:
        return False
    if Application.objects.filter(event=event, applicant_type=kind, phone=phone).exclude(
        status=Application.STATUS_REJECTED,
    ).exists():
        _send(chat_id, _t(session, 'already', kind=_t(session, f'{kind}_word')))
        return True
    return False


def _ask_type(session, chat_id, event):
    buttons = []
    if event.startup_registration_open:
        buttons.append((_t(session, 'startup'), 'type:startup'))
    if event.guest_registration_open:
        buttons.append((_t(session, 'guest'), 'type:guest'))
    if len(buttons) == 1:
        kind = buttons[0][1].split(':', 1)[1]
        if _already_applied(session, chat_id, event, kind):
            return
        session.data['type'] = kind
        _begin_questions(session, chat_id)
        return
    session.step = 'type'
    session.save()
    _send(chat_id, _t(session, 'pick_type'), _inline([buttons]))


def _ask_consent(session, chat_id):
    session.step = 'consent'
    session.save()
    url = f'{settings.SITE_URL}/consent/'
    _send(chat_id, _t(session, 'consent', url=url), _inline([[(_t(session, 'agree'), 'consent:yes')]]))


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
    session.data = {k: d[k] for k in PROFILE_KEYS if k in d}
    session.save()
    _react(chat_id, d.get('last_msg'), '🎉')
    _send(chat_id, _t(session, 'done') + '\n\n' + _t(session, 'restart'), _menu(session))


# ── update handling ────────────────────────────────────────────────────────

def handle_update(update):
    if 'callback_query' in update:
        cq = update['callback_query']
        _api('answerCallbackQuery', callback_query_id=cq['id'])
        msg = cq.get('message') or {}
        chat = msg.get('chat') or {}
        if chat.get('type') != 'private':
            return
        _on_input(chat['id'], cq.get('from', {}), callback=cq.get('data', ''), message_id=msg.get('message_id'))
        return

    msg = update.get('message')
    if not msg or msg.get('chat', {}).get('type') != 'private':
        return
    _on_input(
        msg['chat']['id'], msg.get('from', {}),
        text=(msg.get('text') or '').strip(), contact=msg.get('contact'), message_id=msg.get('message_id'),
    )


def _on_input(chat_id, user, text='', contact=None, callback=None, message_id=None):
    session, _created = BotSession.objects.get_or_create(chat_id=chat_id)

    if text in MENU_ACTIONS:  # a tap on the always-visible menu behaves like the inline button
        callback, text = MENU_ACTIONS[text], ''

    def remember_username():
        username = user.get('username')
        if username and not session.data.get('telegram'):
            session.data['telegram'] = f'@{username}'

    # Commands and buttons that work at any time, with or without an event.
    if text.startswith('/lang'):
        _send(chat_id, TEXTS['ru']['pick_lang'], LANG_PICKER)
        return

    if text.startswith('/start'):
        # The profile survives a restart; registration answers do not.
        session.data = {k: v for k, v in session.data.items() if k in PROFILE_KEYS}
        remember_username()
        session.save()
        _continue(session, chat_id)
        return

    if text.startswith('/profile') or callback == 'profile':
        session.data.pop('edit', None)
        session.step = 'idle'
        session.save()
        _show_profile(session, chat_id)
        return

    if callback == 'events':
        remember_username()
        session.data.pop('edit', None)
        session.save()
        _continue(session, chat_id)
        return

    if callback == 'edit:cancel':
        _ack(chat_id, message_id, _t(session, 'cancel'))
        session.data.pop('edit', None)
        session.step = 'idle'
        session.save()
        _show_profile(session, chat_id)
        return

    if callback == 'edit:usetg':
        username = user.get('username')
        if username:
            session.data['telegram'] = f'@{username}'
            session.data['edit'] = True
            session.save()
            _ack(chat_id, message_id, '✅ ' + session.data['telegram'])
            _saved(session, chat_id)
        return

    if callback and callback.startswith('edit:'):
        field = callback.split(':', 1)[1]
        session.data['edit'] = True
        if field == 'lang':
            session.save()
            _send(chat_id, TEXTS['ru']['pick_lang'], LANG_PICKER)
        elif field == 'phone':
            _ask_phone(session, chat_id)
        elif field in ('name', 'email', 'tg'):
            key = {'name': 'name', 'email': 'email', 'tg': 'telegram'}[field]
            current = session.data.get(key)
            session.step = f'p_{field}'
            session.save()
            if current:
                # Already filled in: show the current value and offer to replace it.
                row = [(_t(session, 'cancel'), 'edit:cancel')]
                username = user.get('username')
                if field == 'tg' and username and f'@{username}' != current:
                    row.insert(0, (_t(session, 'use_tg', u=f'@{username}'), 'edit:usetg'))
                _send(chat_id, _t(session, f'edit_{field}', v=current), _inline([row]))
            else:
                _send(chat_id, _t(session, {'name': 'ask_name', 'email': 'ask_email', 'tg': 'ask_tg'}[field]))
        return

    if callback and callback.startswith('lang:'):
        lang = callback.split(':', 1)[1]
        if lang in TEXTS:
            _ack(chat_id, message_id, '✅ ' + {'ru': 'Русский', 'uz': "O'zbekcha", 'en': 'English'}[lang])
            session.lang = lang
            session.data['lang_set'] = True
            remember_username()
            session.save()
            _saved(session, chat_id)
        return

    step = session.step

    if step == 'phone' and text == _t(session, 'cancel') and session.data.get('edit'):
        session.data.pop('edit', None)
        session.step = 'idle'
        session.save()
        _send(chat_id, '↩️', _menu(session))
        _show_profile(session, chat_id)
        return

    if step == 'phone':
        if contact:
            if contact.get('user_id') != user.get('id'):
                _send(chat_id, _t(session, 'phone_foreign'))
                return
            phone = _normalize_phone(contact.get('phone_number'))
        else:
            phone = _normalize_phone(text)
        if not phone:
            _react(chat_id, message_id, '🤔')
            _send(chat_id, _t(session, 'phone_bad'))
            return
        _react(chat_id, message_id, '👌')
        session.data['phone'] = phone
        remember_username()
        session.save()
        _saved(session, chat_id)
        return

    if step == 'event' and callback and callback.startswith('ev:'):
        event = Event.objects.filter(pk=callback[3:], is_active=True).first()
        if event:
            session.data['event_id'] = event.id
            _ask_type(session, chat_id, event)
        return

    if step == 'type' and callback and callback.startswith('type:'):
        kind = callback.split(':', 1)[1]
        event = Event.objects.filter(pk=session.data.get('event_id')).first()
        if kind in (Application.STARTUP, Application.GUEST) and event and not _already_applied(session, chat_id, event, kind):
            _ack(chat_id, message_id, '✅ ' + _t(session, kind))
            session.data['type'] = kind
            _begin_questions(session, chat_id)
        return

    if step == 'consent':
        if callback == 'consent:yes':
            _ack(chat_id, message_id, _t(session, 'agree'))
            _finish(session, chat_id)
        elif text:
            _send(chat_id, _t(session, 'need_consent'))
        return

    if step == 'link' and callback == 'skip':
        _ack(chat_id, message_id, '⏭ ' + _t(session, 'skip'))
        session.data['link'] = ''
        session.step = 'pitch'
        session.save()
        _send(chat_id, _t(session, 'ask_pitch'))
        return

    # Everything below is a free-text answer.
    if not text:
        if step in ('p_name', 'p_email', 'p_tg', 'project', 'link', 'pitch', 'company', 'why'):
            _send(chat_id, _t(session, 'text_only'))
        else:
            _send(chat_id, _t(session, 'restart'))
        return

    if step == 'p_name':
        _accept(session, chat_id, message_id)
        session.data['name'] = text[:150]
        session.save()
        _saved(session, chat_id)
    elif step == 'p_email':
        try:
            validate_email(text)
        except ValidationError:
            _react(chat_id, message_id, '🤔')
            _send(chat_id, _t(session, 'email_bad'))
            return
        _accept(session, chat_id, message_id)
        session.data['email'] = text
        session.save()
        _saved(session, chat_id)
    elif step == 'p_tg':
        _accept(session, chat_id, message_id)
        session.data['telegram'] = text[:100] if text.startswith('@') else f'@{text[:99]}'
        session.save()
        _saved(session, chat_id)
    elif step == 'project':
        _accept(session, chat_id, message_id)
        session.data['project'] = text[:150]
        session.step = 'link'
        session.save()
        _send(chat_id, _t(session, 'ask_link'), _inline([[(_t(session, 'skip'), 'skip')]]))
    elif step == 'link':
        if not re.match(r'^https?://\S+$', text, re.I):
            _react(chat_id, message_id, '🤔')
            _send(chat_id, _t(session, 'link_bad'), _inline([[(_t(session, 'skip'), 'skip')]]))
            return
        _accept(session, chat_id, message_id)
        session.data['link'] = text[:300]
        session.step = 'pitch'
        session.save()
        _send(chat_id, _t(session, 'ask_pitch'))
    elif step == 'pitch':
        _accept(session, chat_id, message_id)
        session.data['pitch'] = text
        session.save()
        _ask_consent(session, chat_id)
    elif step == 'company':
        _accept(session, chat_id, message_id)
        session.data['company'] = text[:150]
        session.step = 'why'
        session.save()
        _send(chat_id, _t(session, 'ask_why'))
    elif step == 'why':
        _accept(session, chat_id, message_id)
        session.data['why'] = text
        session.save()
        _ask_consent(session, chat_id)
    else:
        _send(chat_id, _t(session, 'restart'))
