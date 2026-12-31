import asyncio
import hashlib
import logging
import os
import subprocess
from tempfile import TemporaryFile

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import connection
from django.http import FileResponse
from django.shortcuts import render
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from .models import BackupAudit


class ArchiveResponse(FileResponse):
    """Read bounded chunks when Django serves the file through ASGI."""
    async def __aiter__(self):
        while chunk := await asyncio.to_thread(self.file_to_stream.read, 128 * 1024):
            yield chunk


@login_required
@never_cache
@require_http_methods(['GET', 'POST'])
def backups(request):
    if not request.user.can_download_backup:
        raise PermissionDenied
    postgres = connection.vendor == 'postgresql'
    if request.method == 'POST' and postgres:
        db = connection.settings_dict
        archive = TemporaryFile()
        try:
            subprocess.run(['pg_dump', '--format=custom', '--no-owner', '--no-acl', '--no-password',
                            '--dbname', db['NAME']], check=True, stdout=archive,
                           stderr=subprocess.PIPE, env={**os.environ, 'PGUSER': db['USER'],
                           'PGPASSWORD': db['PASSWORD'], 'PGHOST': db['HOST'], 'PGPORT': str(db['PORT'])})
            archive.seek(0)
            checksum = hashlib.file_digest(archive, 'sha256').hexdigest()
            archive.seek(0)
            entry = BackupAudit.objects.create(actor=request.user.username, action='dump', sha256=checksum)
            stamp = timezone.now().strftime('%Y%m%d-%H%M%SZ')
            response = ArchiveResponse(archive, as_attachment=True,
                                       filename=f'quendaward-{stamp}-{entry.pk}.dump')
            response['X-Backup-SHA256'] = checksum
            return response
        except (OSError, subprocess.SubprocessError) as exc:
            archive.close()
            logging.getLogger(__name__).error('pg_dump failed: %s', type(exc).__name__)
            messages.error(request, _('No se pudo generar la copia de seguridad.'))
        except BaseException:
            archive.close()
            raise
    entries = BackupAudit.objects.order_by('-pk')
    return render(request, 'coordination/backups.html', {
        'postgres': postgres, 'tab': 'admin', 'section': 'backups',
        'backup_hashes': list(entries.filter(action__in=('dump', 'restore')).values_list('sha256', flat=True)),
        'history': entries[:25], 'last_dump': entries.filter(action='dump').first(),
    })
