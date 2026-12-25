import sqlite3
import tempfile
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import close_old_connections, connection
from django.test import TestCase, TransactionTestCase, Client
from django.urls import reverse
from .models import Award, Reservation
from .services import reserve, release

User = get_user_model()

class CoordinationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="ea1rfi", password="test-pass-12345")
        self.other = User.objects.create_user(username="EA1XYZ", password="test-pass-12345")
        self.award = Award.objects.create(name="EG1TEST")

    def test_switch_releases_previous_and_preserves_history(self):
        first = reserve(self.user, self.award.pk, '20m', 'SSB')
        second = reserve(self.user, self.award.pk, '40m', 'CW')
        first.refresh_from_db()
        self.assertEqual(first.ended_at, second.started_at)
        self.assertEqual(first.released_by, self.user)
        self.assertEqual(Reservation.objects.filter(ended_at__isnull=True).get(), second)

    def test_failed_switch_keeps_previous_reservation(self):
        first = reserve(self.user, self.award.pk, '20m', 'SSB')
        reserve(self.other, self.award.pk, '40m', 'CW')
        for band, mode in [('40m', 'CW'), ('30m', 'SSB'), ('20m', 'SSB')]:
            with self.assertRaises(ValidationError):
                reserve(self.user, self.award.pk, band, mode)
            first.refresh_from_db()
            self.assertIsNone(first.ended_at)

    def test_original_rule_is_per_award_and_enforced_in_database(self):
        from django.db import IntegrityError, transaction
        from django.utils import timezone
        reserve(self.user, self.award.pk, '20m', 'SSB')
        other_award = Award.objects.create(name='EG1SECOND')
        reserve(self.user, other_award.pk, '40m', 'CW')
        with self.assertRaises(IntegrityError), transaction.atomic():
            Reservation.objects.create(operator=self.user, award=self.award,
                band='40m', mode='CW', started_at=timezone.now())
        self.assertEqual(Reservation.objects.filter(ended_at__isnull=True).count(), 2)

    def test_switch_waits_for_confirmation(self):
        first = reserve(self.user, self.award.pk, '20m', 'SSB')
        self.client.force_login(self.user)
        url = reverse('reserve', args=[self.award.pk])
        data = {'band': '40m', 'mode': 'CW'}
        self.assertContains(self.client.post(url, data), 'se liberará automáticamente')
        first.refresh_from_db()
        self.assertIsNone(first.ended_at)
        self.client.post(url, {**data, 'confirmed': '1'})
        first.refresh_from_db()
        self.assertIsNotNone(first.ended_at)

    def test_normalized_callsign_login(self):
        response = self.client.post(reverse("login"), {"username": "ea1rfi", "password": "test-pass-12345"})
        self.assertRedirects(response, reverse("dashboard"))

    def test_no_public_registration(self):
        self.assertEqual(self.client.get("/accounts/signup/").status_code, 404)

    def test_dashboard_and_detail(self):
        self.client.force_login(self.user)
        self.assertContains(self.client.get(reverse("dashboard")), "EG1TEST")
        self.assertContains(self.client.get(reverse("award", args=[self.award.pk])), "Reservar 20m SSB")

    def test_duplicate_slot_rejected(self):
        reserve(self.user, self.award.pk, "20m", "SSB")
        with self.assertRaises(ValidationError):
            reserve(self.other, self.award.pk, "20m", "SSB")
        self.assertEqual(Reservation.objects.count(), 1)

    def test_restricted_award_hidden_and_denied(self):
        self.award.is_restricted = True
        self.award.save()
        self.client.force_login(self.user)
        self.assertNotContains(self.client.get(reverse("dashboard")), "EG1TEST")
        self.assertEqual(self.client.get(reverse("award", args=[self.award.pk])).status_code, 403)
        with self.assertRaises(PermissionDenied):
            reserve(self.user, self.award.pk, "20m", "SSB")
        self.award.members.add(self.user)
        reserve(self.user, self.award.pk, "20m", "SSB")

    def test_only_admin_can_release_other_operator(self):
        row = reserve(self.user, self.award.pk, "20m", "SSB")
        with self.assertRaises(PermissionDenied):
            release(self.other, row.pk)
        self.award.managers.add(self.other)
        with self.assertRaises(PermissionDenied):
            release(self.other, row.pk)
        self.other.is_coordinator = True
        self.other.save()
        release(self.other, row.pk)
        row.refresh_from_db()
        self.assertEqual(row.released_by, self.other)
        self.assertIsNotNone(row.ended_at)

    def test_release_preserves_history_and_allows_new_reservation(self):
        row = reserve(self.user, self.award.pk, "20m", "SSB")
        release(self.user, row.pk)
        release(self.user, row.pk)
        reserve(self.other, self.award.pk, "20m", "SSB")
        self.assertEqual(Reservation.objects.count(), 2)

    def test_inactive_award_and_invalid_pair(self):
        with self.assertRaises(ValidationError):
            reserve(self.user, self.award.pk, "30m", "SSB")
        self.award.is_active = False
        self.award.save()
        with self.assertRaises(ValidationError):
            reserve(self.user, self.award.pk, "20m", "SSB")

    def test_deactivation_denies_existing_session_and_service(self):
        self.client.force_login(self.user)
        User.objects.filter(pk=self.user.pk).update(is_active=False)
        self.assertEqual(self.client.get(reverse("dashboard")).status_code, 302)
        with self.assertRaises(PermissionDenied):
            reserve(self.user, self.award.pk, "20m", "SSB")

    def test_post_and_csrf_required(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        url = reverse("reserve", args=[self.award.pk])
        self.assertEqual(client.get(url).status_code, 405)
        self.assertEqual(client.post(url, {"band": "20m", "mode": "SSB"}).status_code, 403)

    def test_logout_releases_reservations(self):
        row = reserve(self.user, self.award.pk, "20m", "SSB")
        self.client.force_login(self.user)
        self.client.post(reverse("logout"))
        row.refresh_from_db()
        self.assertIsNotNone(row.ended_at)

    def test_admin_can_create_operator(self):
        admin = User.objects.create_superuser("EA1ADMIN", password="admin-test-12345")
        self.client.force_login(admin)
        response = self.client.post(reverse("admin:coordination_operator_add"), {
            "username": "EA1NEW", "operator_name": "Nuevo", "password1": "new-test-pass-19385",
            "password2": "new-test-pass-19385", "usable_password": "true"})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(User.objects.get(username="EA1NEW").check_password("new-test-pass-19385"))

class ConcurrentReservationTests(TransactionTestCase):
    def test_postgresql_same_operator_switches_are_serialized(self):
        if connection.vendor != 'postgresql':
            self.skipTest('Requires PostgreSQL')
        from threading import Barrier
        user = User.objects.create_user(username='EA1SAME')
        award = Award.objects.create(name='EG1SAME')
        barrier = Barrier(2)
        def attempt(band):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                return reserve(user, award.pk, band, 'CW').pk
            finally:
                close_old_connections()
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(attempt, ['20m', '40m']))
        self.assertEqual(Reservation.objects.count(), 2)
        self.assertEqual(Reservation.objects.filter(ended_at__isnull=True).count(), 1)

    def test_postgresql_simultaneous_reservations(self):
        if connection.vendor != "postgresql":
            self.skipTest("Concurrency guarantees must be tested on PostgreSQL (CI service)")
        from threading import Barrier
        users = [User.objects.create_user(username=f"EA1T{i}") for i in range(2)]
        award = Award.objects.create(name="EG1RACE")
        barrier = Barrier(2)
        def attempt(pk):
            close_old_connections()
            try:
                user = User.objects.get(pk=pk)
                barrier.wait(timeout=10)
                try:
                    reserve(user, award.pk, "20m", "CW")
                    return True
                except ValidationError:
                    return False
            finally:
                close_old_connections()
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(attempt, [u.pk for u in users]))
        self.assertEqual(sorted(results), [False, True])
        self.assertEqual(Reservation.objects.count(), 1)

class ImportTests(TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "legacy.db"
        with sqlite3.connect(self.path) as conn:
            conn.executescript("""
                CREATE TABLE operators(callsign TEXT, operator_name TEXT, password_hash TEXT, is_admin INTEGER);
                INSERT INTO operators VALUES('EA1RFI','Daniel','unused',1);
                CREATE TABLE awards(id INTEGER, name TEXT, description TEXT, start_date TEXT, end_date TEXT, is_active INTEGER, is_restricted INTEGER);
                INSERT INTO awards VALUES(42,'EG1TEST','Test',NULL,NULL,1,1);
                CREATE TABLE award_members(award_id INTEGER, operator_callsign TEXT);
                INSERT INTO award_members VALUES(42,'EA1RFI');
                CREATE TABLE award_managers(award_id INTEGER, operator_callsign TEXT);
                CREATE TABLE band_mode_blocks(id INTEGER, operator_callsign TEXT, award_id INTEGER, band TEXT, mode TEXT, blocked_at TEXT);
                INSERT INTO band_mode_blocks VALUES(1,'EA1RFI',42,'20m','SSB','2026-01-01 10:00:00');
                CREATE TABLE block_history(id INTEGER, operator_callsign TEXT, award_id INTEGER, band TEXT, mode TEXT, blocked_at TEXT, unblocked_at TEXT);
                INSERT INTO block_history VALUES(5,'EA1RFI',42,'20m','SSB','2026-01-01 10:00:00',NULL);
                INSERT INTO block_history VALUES(6,'EA1RFI',42,'40m','CW','2026-01-01 08:00:00','2026-01-01 09:00:00');
            """)

    def test_dry_run_and_apply_preserve_source(self):
        original = self.path.read_bytes()
        call_command("import_legacy", str(self.path))
        self.assertFalse(User.objects.exists())
        call_command("import_legacy", str(self.path), apply=True)
        self.assertEqual(self.path.read_bytes(), original)
        user = User.objects.get()
        self.assertFalse(user.has_usable_password())
        self.assertFalse(user.is_superuser)
        self.assertTrue(user.is_coordinator)
        self.assertEqual(Reservation.objects.count(), 2)
        self.assertEqual(Award.objects.get().members.get(), user)
        with self.assertRaises(CommandError):
            call_command("import_legacy", str(self.path), apply=True)

    def test_import_award_image_and_qrz_preserves_source(self):
        from .models import AwardImage
        from .test_award_details import image_bytes
        data = image_bytes()
        with sqlite3.connect(self.path) as conn:
            conn.execute('ALTER TABLE awards ADD COLUMN qrz_link TEXT')
            conn.execute('ALTER TABLE awards ADD COLUMN image_data BLOB')
            conn.execute('ALTER TABLE awards ADD COLUMN image_type TEXT')
            conn.execute('UPDATE awards SET qrz_link=?, image_data=?, image_type=?',
                         ('https://www.qrz.com/db/EG1TEST', data, 'wrong-client-type'))
        original = self.path.read_bytes()
        call_command('import_legacy', str(self.path))
        self.assertFalse(AwardImage.objects.exists())
        call_command('import_legacy', str(self.path), apply=True)
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(Award.objects.get().qrz_link, 'https://www.qrz.com/db/EG1TEST')
        self.assertEqual(bytes(AwardImage.objects.get().data), data)
        self.assertEqual(AwardImage.objects.get().content_type, 'image/png')

    def test_corrupt_legacy_image_rolls_back(self):
        with sqlite3.connect(self.path) as conn:
            conn.execute('ALTER TABLE awards ADD COLUMN image_data BLOB')
            conn.execute('UPDATE awards SET image_data=?', (b'not-an-image',))
        with self.assertRaises(CommandError):
            call_command('import_legacy', str(self.path), apply=True)
        self.assertFalse(User.objects.exists())

    def test_import_announcements_reads_and_rollback(self):
        from .models import Announcement, AnnouncementRead
        with sqlite3.connect(self.path) as conn:
            conn.executescript("""
                CREATE TABLE announcements(id INTEGER, title TEXT, content TEXT, created_by TEXT, created_at TEXT, is_active INTEGER);
                INSERT INTO announcements VALUES(7,'Aviso','Texto','ENVADMIN','2026-01-01 11:00:00',1);
                INSERT INTO announcements VALUES(8,'Antiguo','Texto antiguo','EA1RFI','2026-01-01 10:00:00',0);
                CREATE TABLE announcement_reads(announcement_id INTEGER, operator_callsign TEXT, read_at TEXT);
                INSERT INTO announcement_reads VALUES(7,'EA1RFI','2026-01-01 12:00:00');
            """)
        original = self.path.read_bytes()
        call_command('import_legacy', str(self.path))
        self.assertFalse(Announcement.objects.exists())
        with sqlite3.connect(self.path) as conn:
            conn.execute("UPDATE announcement_reads SET operator_callsign='MISSING'")
        with self.assertRaises(CommandError):
            call_command('import_legacy', str(self.path), apply=True)
        self.assertFalse(Announcement.objects.exists())
        self.assertFalse(User.objects.exists())
        self.path.write_bytes(original)
        call_command('import_legacy', str(self.path), apply=True)
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(Announcement.objects.count(), 2)
        self.assertEqual(Announcement.objects.get(legacy_id=7).created_by, 'ENVADMIN')
        self.assertFalse(Announcement.objects.get(legacy_id=8).is_active)
        self.assertEqual(AnnouncementRead.objects.get().operator.username, 'EA1RFI')
        self.assertEqual(AnnouncementRead.objects.get().read_at.hour, 12)

    def test_broken_reference_rolls_back(self):
        with sqlite3.connect(self.path) as conn:
            conn.execute("UPDATE award_members SET operator_callsign='MISSING'")
        with self.assertRaises(CommandError):
            call_command("import_legacy", str(self.path), apply=True)
        self.assertFalse(User.objects.exists())

class SubpathTests(TestCase):
    def test_proxy_mount_links_cookies_redirects_and_static(self):
        from django.test import override_settings
        from django.urls import set_script_prefix
        with override_settings(FORCE_SCRIPT_NAME='/quendaward', STATIC_URL='/quendaward/static/',
                               WHITENOISE_STATIC_PREFIX='/static/',
                               SESSION_COOKIE_PATH='/quendaward/', CSRF_COOKIE_PATH='/quendaward/'):
            set_script_prefix('/quendaward/')
            try:
                # Nginx removes the prefix from the upstream PATH_INFO.
                response = self.client.get('/accounts/login/')
                self.assertContains(response, '/quendaward/static/app.css')
                self.assertEqual(response.cookies['quendaward_csrftoken']['path'], '/quendaward/')
                User.objects.create_user(username='EA1PREFIX', password='prefix-test-pass-283')
                response = self.client.post('/accounts/login/', {'username': 'EA1PREFIX', 'password': 'prefix-test-pass-283'})
                self.assertEqual(response['Location'], '/quendaward/')
                self.assertEqual(response.cookies['quendaward_sessionid']['path'], '/quendaward/')
                response = self.client.get('/')
                self.assertContains(response, '/quendaward/accounts/logout/')
                response = self.client.get('/static/app.css')
                self.assertEqual(response.status_code, 200)
                response.close()
            finally:
                set_script_prefix('/')

class InterfaceTests(TestCase):
    def setUp(self):
        self.operator = User.objects.create_user(username='EA1UI')
        self.manager = User.objects.create_user(username='EA1MANAGER')
        self.award = Award.objects.create(name='EG1UI')
        self.client.force_login(self.operator)

    def test_matrix_has_valid_slots_and_occupied_callsign(self):
        reserve(self.operator, self.award.pk, '20m', 'SSB')
        response = self.client.get(reverse('award', args=[self.award.pk]))
        self.assertContains(response, 'Reservar 40m CW')
        self.assertNotContains(response, 'Reservar 30m SSB')
        self.assertContains(response, 'Liberar 20m SSB de EA1UI')
        self.assertEqual(len(response.context['matrix']), 15)
        self.assertEqual(response.context['band_count'], 1)

    def test_award_band_mode_configuration_controls_matrix_and_service(self):
        self.award.allowed_bands = ['20m', '40m']
        self.award.allowed_modes = ['CW']
        self.award.save()
        response = self.client.get(reverse('award', args=[self.award.pk]))
        self.assertContains(response, 'Reservar 20m CW')
        self.assertNotContains(response, 'Reservar 20m SSB')
        self.assertNotContains(response, 'Reservar 15m CW')
        with self.assertRaises(ValidationError):
            reserve(self.operator, self.award.pk, '20m', 'SSB')
        reserve(self.operator, self.award.pk, '20m', 'CW')

    def test_statistics_uses_finished_reservations(self):
        from datetime import timedelta
        from django.utils import timezone
        start = timezone.now() - timedelta(minutes=30)
        Reservation.objects.create(award=self.award, operator=self.operator, band='20m', mode='SSB',
                                   started_at=start, ended_at=start + timedelta(minutes=20))
        reserve(self.operator, self.award.pk, '40m', 'CW')
        response = self.client.get(reverse('statistics', args=[self.award.pk]))
        self.assertEqual(response.context['count'], 1)
        self.assertEqual(response.context['total_minutes'], 20)
        self.assertContains(response, 'data-save="overview"')
        recent = self.client.get(reverse('statistics', args=[self.award.pk]), {'section': 'recent'})
        self.assertContains(recent, 'data-save="overview"')
        self.assertNotContains(recent, 'data-save="chart"')
        self.award.is_restricted = True
        self.award.save()
        self.assertEqual(self.client.get(reverse('statistics', args=[self.award.pk])).status_code, 403)

    def test_only_coordinators_can_create_awards(self):
        self.assertEqual(self.client.post(reverse('manage-awards'), {'name': 'EG1NEW'}).status_code, 403)
        self.operator.is_coordinator = True
        self.operator.save()
        response = self.client.post(reverse('manage-awards'), {'name': 'EG1NEW', 'is_active': 'on'})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Award.objects.filter(name='EG1NEW').exists())

    def test_manager_cannot_grant_manager_role_via_forged_post(self):
        self.award.managers.add(self.manager)
        self.client.force_login(self.manager)
        url = reverse('manage-award', args=[self.award.pk])
        response = self.client.post(url, {'name': 'EG1UI', 'is_active': 'on',
                                         'managers': [self.operator.pk], 'members': [self.operator.pk]})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(list(self.award.managers.all()), [self.manager])
        self.assertEqual(list(self.award.members.all()), [self.operator])

    def test_edit_date_validation_and_no_access_to_other_awards(self):
        self.award.managers.add(self.manager)
        self.client.force_login(self.manager)
        response = self.client.post(reverse('manage-award', args=[self.award.pk]),
                                    {'name': 'EG1UI', 'start_date': '2026-12-10', 'end_date': '2026-12-01'})
        self.assertEqual(response.status_code, 200)
        self.assertIn('end_date', response.context['form'].errors)
        other = Award.objects.create(name='EG1OTHER')
        self.assertEqual(self.client.get(reverse('manage-award', args=[other.pk])).status_code, 403)

class LiveAndControlTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='EA1LIVE', password='live-test-1234')
        self.other = User.objects.create_user(username='EA1OTHER')
        self.admin = User.objects.create_user(username='EA1CONTROL', is_coordinator=True)
        self.award = Award.objects.create(name='EG1LIVE')
        self.client.force_login(self.user)

    def test_reservation_requires_confirmation_and_rechecks_conflict(self):
        url = reverse('reserve', args=[self.award.pk])
        data = {'band': '20m', 'mode': 'SSB'}
        self.assertContains(self.client.post(url, data), 'Confirmar reserva')
        self.assertFalse(Reservation.objects.exists())
        reserve(self.other, self.award.pk, '20m', 'SSB')
        response = self.client.post(url, {**data, 'confirmed': '1'}, follow=True)
        self.assertContains(response, 'ya están ocupados')
        self.assertEqual(Reservation.objects.get().operator, self.other)

    def test_release_requires_confirmation(self):
        row = reserve(self.user, self.award.pk, '20m', 'SSB')
        url = reverse('release', args=[row.pk])
        self.assertContains(self.client.post(url), 'Confirmar desbloqueo')
        row.refresh_from_db()
        self.assertIsNone(row.ended_at)
        self.client.post(url, {'confirmed': '1'})
        row.refresh_from_db()
        self.assertIsNotNone(row.ended_at)

    def test_snapshot_changes_between_clients_and_sends_only_changed_html(self):
        url = reverse('activity-state', args=[self.award.pk])
        first = self.client.get(url).json()
        self.assertIn('html', first)
        same = self.client.get(url, {'revision': first['revision']}).json()
        self.assertNotIn('html', same)
        row = reserve(self.other, self.award.pk, '20m', 'SSB')
        second = self.client.get(url, {'revision': first['revision']}).json()
        self.assertNotEqual(first['revision'], second['revision'])
        self.assertIn('EA1OTHER', second['html'])
        self.assertNotIn('Liberar 20m SSB de EA1OTHER', second['html'])
        release(self.other, row.pk)
        third = self.client.get(url, {'revision': second['revision']}).json()
        self.assertNotEqual(third['revision'], second['revision'])

    def test_live_permissions_and_deactivation_are_rechecked(self):
        self.award.is_restricted = True
        self.award.save()
        url = reverse('activity-state', args=[self.award.pk])
        self.assertEqual(self.client.get(url).status_code, 403)
        self.award.members.add(self.user)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.award.members.remove(self.user)
        self.assertEqual(self.client.get(url).status_code, 403)
        User.objects.filter(pk=self.user.pk).update(is_active=False)
        self.assertEqual(self.client.get(url).status_code, 302)

    def test_native_admin_is_authorized_and_cannot_escalate_to_technical_admin(self):
        self.assertEqual(self.client.get(reverse('control')).status_code, 403)
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse('control')), 'Bloqueos activos')
        response = self.client.post(reverse('control'), {'username': 'ea1new', 'operator_name': 'Nuevo',
            'password1': 'temporary-safe-pass-139', 'password2': 'temporary-safe-pass-139',
            'is_superuser': 'on', 'is_staff': 'on'})
        self.assertEqual(response.status_code, 302)
        created = User.objects.get(username='EA1NEW')
        self.assertFalse(created.is_staff)
        self.assertFalse(created.is_superuser)
        self.assertTrue(created.check_password('temporary-safe-pass-139'))

    def test_native_admin_deactivation_preserves_history_and_protects_self(self):
        row = reserve(self.user, self.award.pk, '20m', 'SSB')
        self.client.force_login(self.admin)
        self.client.post(reverse('operator-edit', args=[self.user.pk]), {'operator_name': 'Inactivo'})
        self.user.refresh_from_db()
        row.refresh_from_db()
        self.assertFalse(self.user.is_active)
        self.assertIsNotNone(row.ended_at)
        self.client.post(reverse('operator-edit', args=[self.admin.pk]), {'operator_name': 'Admin'})
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)
        self.assertTrue(self.admin.is_coordinator)

    def test_native_admin_cannot_edit_or_reset_technical_account(self):
        tech = User.objects.create_superuser('EA1TECH', password='technical-test-234')
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse('operator-edit', args=[tech.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse('operator-password', args=[tech.pk]), {
            'new_password1': 'another-test-pass-193', 'new_password2': 'another-test-pass-193'}).status_code, 403)

    def test_native_password_reset(self):
        self.client.force_login(self.admin)
        response = self.client.post(reverse('operator-password', args=[self.user.pk]), {
            'new_password1': 'another-test-pass-193', 'new_password2': 'another-test-pass-193'})
        self.assertEqual(response.status_code, 302)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('another-test-pass-193'))


class ReservationRepairMigrationTests(TransactionTestCase):
    def test_existing_duplicates_keep_latest_and_history(self):
        from django.db.migrations.executor import MigrationExecutor
        from django.utils import timezone
        executor = MigrationExecutor(connection)
        old = [('coordination', '0002_operator_is_coordinator')]
        new = [('coordination', '0003_reservation_one_active_reservation_per_operator_award')]
        executor.migrate(old)
        try:
            apps = executor.loader.project_state(old).apps
            user = apps.get_model('coordination', 'Operator').objects.create(username='EA1REPAIR')
            award = apps.get_model('coordination', 'Award').objects.create(name='EG1REPAIR')
            rows = apps.get_model('coordination', 'Reservation').objects
            now = timezone.now()
            first = rows.create(operator_id=user.pk, award_id=award.pk, band='20m', mode='SSB', started_at=now)
            second = rows.create(operator_id=user.pk, award_id=award.pk, band='40m', mode='CW', started_at=now)
            executor = MigrationExecutor(connection)
            executor.migrate(new)
            first.refresh_from_db()
            second.refresh_from_db()
            self.assertIsNotNone(first.ended_at)
            self.assertIsNone(first.released_by_id)
            self.assertIsNone(second.ended_at)
            self.assertEqual(rows.count(), 2)
        finally:
            executor = MigrationExecutor(connection)
            executor.migrate(executor.loader.graph.leaf_nodes())
