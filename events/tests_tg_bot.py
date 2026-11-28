from datetime import date, time
from unittest import mock

from django.test import TestCase, override_settings

from . import tg_bot
from .models import Application, BotSession, Event

U = {'id': 7, 'username': 'alice'}
CONTACT = {'phone_number': '998901234567', 'user_id': 7}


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
        self.event = Event.objects.create(title='Fergana', date=date(2027, 1, 1), time=time(18, 0), place='X')
        p = mock.patch.object(tg_bot, '_api')
        self.api = p.start()
        self.addCleanup(p.stop)
        p = mock.patch.object(tg_bot, 'notify_new_application_telegram')
        self.notify = p.start()
        self.addCleanup(p.stop)

    def run_steps(self, *updates):
        for u in updates:
            tg_bot.handle_update(u)

    def onboard(self):
        self.run_steps(msg('/start'), cb('lang:en'), msg(contact=CONTACT), msg('Alice A'), msg('a@b.co'))

    def step(self):
        return BotSession.objects.get().step

    def test_onboarding_collects_profile_then_shows_events(self):
        self.onboard()
        s = BotSession.objects.get()
        self.assertEqual(s.step, 'event')
        self.assertEqual(
            {k: s.data[k] for k in ('phone', 'name', 'email', 'telegram')},
            {'phone': '+998901234567', 'name': 'Alice A', 'email': 'a@b.co', 'telegram': '@alice'},
        )
        sent = [c.kwargs.get('text', '') for c in self.api.call_args_list]
        self.assertTrue(any('Fergana' in t for t in sent))  # event card shown, nothing registered yet
        self.assertEqual(Application.objects.count(), 0)

    def test_startup_registration_asks_only_event_questions(self):
        self.onboard()
        self.run_steps(cb('ev:%d' % self.event.id), cb('type:startup'), msg('Proj'),
                       msg('https://x.y/deck.pdf'), msg('We do X'), cb('consent:yes'))
        a = Application.objects.get()
        self.assertEqual((a.applicant_type, a.name, a.email, a.phone, a.telegram, a.link, a.photo_consent),
                         ('startup', 'Alice A', 'a@b.co', '+998901234567', '@alice', 'https://x.y/deck.pdf', True))

    def test_guest_registration(self):
        self.onboard()
        self.run_steps(cb('ev:%d' % self.event.id), cb('type:guest'), msg('Co'), msg('because'), cb('consent:yes'))
        a = Application.objects.get()
        self.assertEqual((a.applicant_type, a.company, a.why, a.name), ('guest', 'Co', 'because', 'Alice A'))

    def test_rejects_foreign_number_and_other_users_contact(self):
        self.run_steps(msg('/start'), cb('lang:en'), msg('+79161234567'),
                       msg(contact={'phone_number': '998901234567', 'user_id': 999}))
        self.assertEqual(self.step(), 'phone')

    def test_bad_email_is_rejected(self):
        self.run_steps(msg('/start'), cb('lang:en'), msg('901234567'), msg('Bob'), msg('not-an-email'))
        self.assertEqual(self.step(), 'p_email')

    def test_no_application_without_consent(self):
        self.onboard()
        self.run_steps(cb('ev:%d' % self.event.id), cb('type:guest'), msg('Co'), msg('why'), msg('no'))
        self.assertEqual(Application.objects.count(), 0)

    def test_returning_user_goes_straight_to_events_and_duplicate_is_blocked(self):
        self.onboard()
        self.run_steps(cb('ev:%d' % self.event.id), cb('type:guest'), msg('Co'), msg('why'), cb('consent:yes'))
        self.api.reset_mock()
        self.run_steps(msg('/start'))
        self.assertEqual(self.step(), 'event')
        self.run_steps(cb('ev:%d' % self.event.id), cb('type:guest'))
        self.assertEqual(self.step(), 'type')  # blocked: already applied
        self.assertEqual(Application.objects.count(), 1)

    def test_profile_can_be_edited_without_any_event(self):
        self.onboard()
        self.run_steps(msg('/profile'), cb('edit:email'), msg('new@b.co'))
        s = BotSession.objects.get()
        self.assertEqual(s.data['email'], 'new@b.co')
        self.assertNotIn('edit', s.data)
        self.run_steps(cb('edit:name'), msg('Alice B'), cb('edit:phone'), msg('+998 93 111 22 33'))
        s = BotSession.objects.get()
        self.assertEqual((s.data['name'], s.data['phone']), ('Alice B', '+998931112233'))
        # an edit must not start a registration
        self.assertEqual(Application.objects.count(), 0)

    def sent_texts(self):
        return [c.kwargs.get('text', '') for c in self.api.call_args_list]

    def test_edit_shows_current_value_instead_of_asking_again(self):
        self.onboard()
        for field, current in (('email', 'a@b.co'), ('name', 'Alice A'), ('tg', '@alice'), ('phone', '+998901234567')):
            self.api.reset_mock()
            self.run_steps(cb('edit:' + field))
            self.assertTrue(any(current in t and 'To change' in t for t in self.sent_texts()), field)

    def test_cancel_edit_keeps_value_and_leaves_edit_mode(self):
        self.onboard()
        self.run_steps(cb('edit:email'), cb('edit:cancel'))
        s = BotSession.objects.get()
        self.assertEqual((s.step, s.data['email']), ('idle', 'a@b.co'))
        self.assertNotIn('edit', s.data)
        self.run_steps(cb('edit:phone'), msg('↩️ Cancel'))
        s = BotSession.objects.get()
        self.assertEqual((s.step, s.data['phone']), ('idle', '+998901234567'))
        self.assertNotIn('edit', s.data)

    def test_edited_profile_is_used_in_next_application(self):
        self.onboard()
        self.run_steps(cb('edit:email'), msg('new@b.co'))
        self.run_steps(cb('events'), cb('ev:%d' % self.event.id), cb('type:guest'), msg('Co'), msg('why'), cb('consent:yes'))
        self.assertEqual(Application.objects.get().email, 'new@b.co')

    def test_webhook_secret(self):
        r = self.client.post('/tg/webhook/', '{}', content_type='application/json')
        self.assertEqual(r.status_code, 403)
        r = self.client.post('/tg/webhook/', '{}', content_type='application/json',
                             headers={'X-Telegram-Bot-Api-Secret-Token': 's'})
        self.assertEqual(r.status_code, 200)
