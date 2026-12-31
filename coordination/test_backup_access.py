from unittest.mock import patch

from django.core.exceptions import PermissionDenied
from django.template.loader import render_to_string
from django.test import RequestFactory, SimpleTestCase
from django.urls import reverse

from .backups import backups
from .control import EditOperatorForm, require_edit
from .models import Operator


class BackupAccessTests(SimpleTestCase):
    def test_tab_matches_access_policy(self):
        for attrs, allowed in [
            ({}, False),
            ({'is_staff': True}, False),
            ({'is_coordinator': True}, False),
            ({'backup_access': True}, False),
            ({'backup_access': True, 'is_coordinator': True}, True),
            ({'is_superuser': True}, True),
            ({'is_superuser': True, 'is_active': False}, False),
        ]:
            with self.subTest(attrs=attrs):
                user = Operator(**attrs)
                html = render_to_string('coordination/control_tabs.html', {'user': user})
                self.assertEqual(reverse('backups') in html, allowed)
                self.assertEqual(user.can_download_backup, allowed)

    @patch('coordination.backups.subprocess.run')
    def test_revocation_blocks_direct_requests(self, dump):
        user = Operator(is_coordinator=True, backup_access=True)
        for field in ('is_active', 'is_coordinator', 'backup_access'):
            setattr(user, field, False)
            for method in ('GET', 'POST'):
                request = RequestFactory().generic(method, reverse('backups'))
                request.user = user
                with self.assertRaises(PermissionDenied):
                    backups(request)
            setattr(user, field, True)
        dump.assert_not_called()

    def test_operator_editor_cannot_grant_access_or_take_over_backup_account(self):
        self.assertNotIn('backup_access', EditOperatorForm.base_fields)
        coordinator = Operator(pk=1, is_coordinator=True)
        target = Operator(pk=2, is_coordinator=True, backup_access=True)
        with self.assertRaises(PermissionDenied):
            require_edit(coordinator, target)
        require_edit(Operator(pk=3, is_superuser=True), target)
