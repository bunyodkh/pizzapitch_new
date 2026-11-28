from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from events.tg_bot import _api


class Command(BaseCommand):
    help = 'Point the registration bot at this site (or remove the webhook with --delete).'

    def add_arguments(self, parser):
        parser.add_argument('--delete', action='store_true')

    def handle(self, *args, **opts):
        if not settings.TELEGRAM_REGISTRATION_BOT_TOKEN or not settings.TELEGRAM_WEBHOOK_SECRET:
            raise CommandError('Set TELEGRAM_REGISTRATION_BOT_TOKEN and TELEGRAM_WEBHOOK_SECRET first.')
        if opts['delete']:
            resp = _api('deleteWebhook')
        else:
            resp = _api(
                'setWebhook', url=f'{settings.SITE_URL}/tg/webhook/',
                secret_token=settings.TELEGRAM_WEBHOOK_SECRET,
                allowed_updates=['message', 'callback_query'],
            )
        if not opts['delete']:
            _api('setMyCommands', commands=[
                {'command': 'start', 'description': 'Events / Мероприятия / Tadbirlar'},
                {'command': 'profile', 'description': 'My profile / Профиль / Profil'},
                {'command': 'lang', 'description': 'Language / Язык / Til'},
            ])
        self.stdout.write(resp.text if resp is not None else 'request failed')
