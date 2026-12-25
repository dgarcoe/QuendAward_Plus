"""Regression checks for reverse proxy paths and legacy imports."""

from uuid import UUID

from django.test import SimpleTestCase
from django.urls import get_script_prefix, resolve, reverse, set_script_prefix

from . import views
from .web import accounts, activity, awards, logbook, reservations


class RouteTests(SimpleTestCase):
    def test_operator_routes_under_proxy(self):
        self.addCleanup(set_script_prefix, get_script_prefix())
        set_script_prefix('/quendaward/')
        for name, args, suffix, handler in [
            ('dashboard', [], '', activity.dashboard),
            ('settings', [], 'settings/', accounts.settings_view),
            ('manage-award', [2], 'manage/2/', awards.manage_awards),
            ('qso-log', [2], 'awards/2/qsos/', logbook.qso_log),
            ('reserve', [2], 'awards/2/reserve/', reservations.reserve_view),
        ]:
            with self.subTest(name=name):
                self.assertEqual(reverse(name, args=args), '/quendaward/' + suffix)
                self.assertIs(resolve('/' + suffix).func, handler)
                self.assertIs(getattr(views, handler.__name__), handler)

    def test_public_route_precedence(self):
        token = UUID(int=1)
        for name, arg in [
            ('qsl-public', token),
            ('qsl-callsign', 'EG1TEST/P'),
            ('diploma-public', 'EG1TEST/P'),
        ]:
            match = resolve(reverse(name, args=[arg]).removeprefix(get_script_prefix().rstrip('/')))
            self.assertEqual(match.url_name, name)
            self.assertIn(arg, match.kwargs.values())
