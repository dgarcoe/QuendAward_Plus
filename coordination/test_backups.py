from tempfile import TemporaryFile

from django.test import TestCase
from django.urls import reverse

from .backups import ArchiveResponse
from .models import Operator


class BackupTests(TestCase):
    def test_only_superusers_can_request_an_archive(self):
        operator = Operator.objects.create_user(username='EA1TEST', is_coordinator=True)
        self.client.force_login(operator)
        url = reverse('backups')
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(url).status_code, 403)
        operator.is_superuser = True
        operator.save()
        self.assertEqual(self.client.get(url).status_code, 200)

    async def test_asgi_download_uses_multiple_chunks(self):
        with TemporaryFile() as archive:
            payload = b'Q' * 300000
            archive.write(payload)
            archive.seek(0)
            response = ArchiveResponse(archive)
            chunks = [chunk async for chunk in response]
            self.assertGreater(len(chunks), 1)
            self.assertEqual(b''.join(chunks), payload)
