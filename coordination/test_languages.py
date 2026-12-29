from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse

from .models import Award, Operator, TelegramAccount
from .telegram import command
from .services import reserve
from .management.commands.telegram_bot import deliver


class LanguageTests(TestCase):
    def setUp(self):
        self.user = Operator.objects.create_user(username='EA1ABC', password='pw')
        self.award = Award.objects.create(name='EG1RKV')
        TelegramAccount.objects.create(chat_id=42, operator=self.user, award=self.award, notifications=True)

    def test_guest_login_and_web_preference(self):
        self.client.post(reverse('choose-language'), {'language': 'en', 'next': reverse('login')})
        login = self.client.get(reverse('login'))
        self.assertContains(login, 'Operator login')
        self.assertNotContains(login, 'language-picker')
        self.assertNotContains(login, 'name="language"')
        self.client.post(reverse('login'), {'username': self.user.username, 'password': 'pw'})
        self.user.refresh_from_db()
        self.assertEqual(self.user.language, 'en')
        page = self.client.get(reverse('award', args=[self.award.pk]))
        self.assertContains(page, 'language-picker')
        self.assertContains(page, 'Select an available slot')
        self.assertContains(page, 'Your existing reservation')
        self.assertEqual(command(42, '/lang gl'), 'Idioma actualizado.')
        self.assertContains(self.client.get(reverse('award', args=[self.award.pk])), 'Selecciona unha cela')
        self.assertIn('Selecciona a banda', command(42, '/block')['text'])
        self.assertEqual(command(42, '/lang en'), 'Language updated.')
        self.assertIn('Confirm reservation', str(command(42, '/block 20m SSB')))

    def test_per_recipient_notice(self):
        command(42, '/lang en')
        reserve(Operator.objects.create_user(username='EA1XYZ'), self.award.pk, '20m', 'SSB')
        with patch('coordination.management.commands.telegram_bot.api') as api:
            deliver()
            self.assertIn('EA1XYZ reserved 20m on SSB', api.call_args.kwargs['text'])

    def test_public_language_is_independent_of_login_and_account(self):
        from .models import Diploma, DiplomaIssue, QSLCard

        card = QSLCard.objects.create(award=self.award, enabled=True)
        diploma = Diploma.objects.create(award=self.award, name='Gold', enabled=True, ranking=True)
        issue = DiplomaIssue.objects.create(diploma=diploma, serial=1, call='EA1ABC')
        urls = [
            reverse('qsl-callsign', args=[self.award.name]),
            reverse('qsl-public', args=[card.token]),
            reverse('diploma-public', args=[self.award.name]),
            reverse('diploma-id', args=[self.award.pk]),
            reverse('diploma-ranking', args=[diploma.pk]),
            reverse('diploma-verify', args=[issue.token]),
        ]
        for url in urls:
            page = self.client.get(url)
            self.assertContains(page, '<html lang="en">')
            self.assertContains(page, 'public.css')
            self.assertEqual(page['Content-Language'], 'en')
        self.assertContains(self.client.get(urls[0]), 'Find contacts')
        self.assertContains(self.client.get(urls[2]), 'Check progress')
        self.client.post(reverse('choose-language'), dict(language='gl', scope='public', next=urls[0]))
        self.assertContains(self.client.get(urls[2]), '<html lang="gl">')
        self.assertContains(self.client.get(reverse('login')), '<html lang="es">')
        self.client.force_login(self.user)
        self.client.post(reverse('choose-language'), dict(language='en', scope='public', next=urls[0]))
        self.assertContains(self.client.get(urls[0]), '<html lang="en">')
        self.user.refresh_from_db()
        self.assertEqual(self.user.language, 'es')
