from datetime import date, time
from unittest import mock

from django.test import TestCase, override_settings

from . import tg_bot
from .models import Application, Event

U = {'id': 7, 'username': 'alice'}


def msg(text=None, contact=None):
    m = {'chat': {'id': 7, 'type': 'private'}, 'from': U}
    if text is not None:
        m['text'] = text
    if contact is not None:
        m['contact'] = contact
    return {'message': m}


def cb(data):
    return {'callback_query': {'id': '1', 'data': data, 'from': U,
                               'message': {'chat': {'id': 7, 'type': 'private'}}}}


@override_settings(TELEGRAM_REGISTRATION_BOT_TOKEN='t', TELEGRAM_WEBHOOK_SECRET='s')
class BotFlowTests(TestCase):
    def setUp(self):
        Event.objects.create(title='Fergana', date=date(2027, 1, 1), time=time(18, 0), place='X')
        p = mock.patch.object(tg_bot, '_api')
        self.api = p.start()
        self.addCleanup(p.stop)
        p = mock.patch.object(tg_bot, 'notify_new_application_telegram')
        self.notify = p.start()
        self.addCleanup(p.stop)

    def run_steps(self, *updates):
        for u in updates:
            tg_bot.handle_update(u)

    def test_startup_flow(self):
        self.run_steps(
            msg('/start'), cb('lang:en'),
            msg(contact={'phone_number': '998901234567', 'user_id': 7}),
            cb('type:startup'), msg('Alice'), msg('a@b.co'), msg('Proj'),
            msg('https://x.y/deck.pdf'), msg('We do X'), cb('consent:yes'),
        )
        a = Application.objects.get()
        self.assertEqual((a.applicant_type, a.phone, a.telegram, a.link, a.photo_consent),
                         ('startup', '+998901234567', '@alice', 'https://x.y/deck.pdf', True))

    def test_guest_flow_and_skip(self):
        self.run_steps(
            msg('/start'), cb('lang:ru'), msg('90 123 45 67'),
            cb('type:guest'), msg('Bob'), msg('b@b.co'), msg('Co'), msg('because'), cb('consent:yes'),
        )
        a = Application.objects.get()
        self.assertEqual((a.applicant_type, a.phone, a.company), ('guest', '+998901234567', 'Co'))

    def test_rejects_foreign_number_and_other_users_contact(self):
        self.run_steps(msg('/start'), cb('lang:en'), msg('+79161234567'),
                       msg(contact={'phone_number': '998901234567', 'user_id': 999}))
        self.assertEqual(Application.objects.count(), 0)
        from .models import BotSession
        self.assertEqual(BotSession.objects.get().step, 'phone')

    def test_no_application_without_consent(self):
        self.run_steps(msg('/start'), cb('lang:en'), msg('901234567'), cb('type:guest'),
                       msg('Bob'), msg('b@b.co'), msg('Co'), msg('why'), msg('no'))
        self.assertEqual(Application.objects.count(), 0)

    def test_webhook_secret(self):
        r = self.client.post('/tg/webhook/', '{}', content_type='application/json')
        self.assertEqual(r.status_code, 403)
        r = self.client.post('/tg/webhook/', '{}', content_type='application/json',
                             headers={'X-Telegram-Bot-Api-Secret-Token': 's'})
        self.assertEqual(r.status_code, 200)
