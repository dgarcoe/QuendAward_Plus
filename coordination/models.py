import uuid
from . import activity_policy
from django.utils.translation import gettext_lazy as _
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone
from django.db.models import Q
from django.db.models.functions import Upper
from .award_media import validate_qrz_link
from django.core.exceptions import ValidationError

BANDS = ["160m", "80m", "60m", "40m", "30m", "20m", "17m", "15m", "12m", "10m", "8m", "6m", "2m", "70cm", "SAT"]
MODES = ["SSB", "CW", "FM", "FT8", "FT4", "RTTY"]
# Operational compatibility policy carried over from QuendAward, not a legal band plan.
BAND_MODES = {b: list(MODES) for b in BANDS}
for b in ["160m", "80m", "40m", "20m", "17m", "15m", "12m"]:
    BAND_MODES[b] = [m for m in MODES if m != "FM"]
for b in ["60m", "30m"]:
    BAND_MODES[b] = ["CW", "FT8", "FT4", "RTTY"]
BAND_MODES["8m"] = ["SSB", "CW", "FT8", "FT4"]
BAND_MODES["SAT"] = ["SSB", "CW", "FM"]


def validate_bands(value):
    if not isinstance(value, list) or any(b not in BANDS for b in value):
        raise ValidationError('Selecciona bandas válidas.')


def validate_modes(value):
    if not isinstance(value, list) or any(m not in MODES for m in value):
        raise ValidationError('Selecciona modos válidos.')

class Operator(AbstractUser):
    """Stable numeric identity; username is the operator's callsign."""
    preferences = models.JSONField(default=dict, blank=True, editable=False)
    authentik_managed = models.BooleanField(default=False)
    language = models.CharField(max_length=2, choices=[("es", "Castellano"), ("gl", "Galego"), ("en", "English")], default="es")
    is_coordinator = models.BooleanField(default=False, help_text="Administración global de diplomas; no concede acceso al panel Django.")
    backup_access = models.BooleanField(
        _("Descargar copias de seguridad"), default=False,
        help_text=_("Solo para coordinadores. Permite descargar todos los datos de QuendAward Plus."),
    )

    @property
    def can_download_backup(self):
        return self.is_active and (self.is_superuser or (self.is_coordinator and self.backup_access))

    operator_name = models.CharField(max_length=150, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(Upper("username"), name="unique_callsign_case_insensitive")]

    def save(self, *args, **kwargs):
        self.username = self.username.strip().upper()
        super().save(*args, **kwargs)

    def __str__(self):
        return self.username

class ExternalIdentity(models.Model):
    """OIDC identity linked by an administrator or provisioned via SCIM."""
    operator = models.ForeignKey(Operator, on_delete=models.PROTECT)
    issuer = models.URLField(max_length=500)
    subject = models.CharField(max_length=255)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["issuer", "subject"], name="unique_external_identity")]

class Award(models.Model):
    sync_disabled = models.BooleanField(default=False)
    group_scoring_modes = models.BooleanField(default=True, editable=False)
    public_standings = models.BooleanField(default=False, editable=False)
    diploma_rates = models.JSONField(default=dict, blank=True, editable=False)
    time_zone = models.CharField(_("Zona horaria de la actividad"), max_length=64, default="UTC")
    review_until = models.DateTimeField(null=True, editable=False)

    @property
    def state(self):
        return activity_policy.state_at(self, timezone.now())

    def operating_at(self, instant):
        state = activity_policy.state_at(self, instant)
        return self.is_active and not state.scheduled and not state.finished

    @property
    def operating(self):
        return self.operating_at(timezone.now())

    @property
    def closing_time(self):
        return activity_policy.closing_time(self)

    @property
    def scheduled(self):
        return self.state.scheduled

    @property
    def finished(self):
        return self.state.finished

    @property
    def log_locked(self):
        return self.state.log_locked

    @property
    def reviewing(self):
        return self.state.reviewing

    @property
    def frozen(self):
        return self.state.frozen

    duplicate_rule = models.CharField(
        _("Criterio de duplicados del libro de QSOs"), max_length=20, default="none",
        choices=[
            ("none", _("Sin restricciones")),
            ("band_mode", _("Uno por banda y modo en toda la actividad")),
            ("daily_band_mode", _("Uno por banda y modo al día")),
            ("daily_band", _("Uno por banda al día, sin distinguir modo")),
            ("daily", _("Uno al día")),
            ("once", _("Uno en toda la actividad")),
        ],
        help_text=_("Por indicativo contactado, entre todos los operadores. Cuenta el primer QSO en UTC. Se conserva el historial."),
    )

    name = models.CharField(max_length=120, unique=True)
    description = models.TextField(blank=True)
    qrz_link = models.URLField(max_length=500, blank=True, validators=[validate_qrz_link])
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    is_restricted = models.BooleanField(default=False)
    allowed_bands = models.JSONField(default=list, blank=True, validators=[validate_bands])
    allowed_modes = models.JSONField(default=list, blank=True, validators=[validate_modes])
    # Explicit band/mode cells; empty keeps the legacy meaning of all compatible cells.
    allowed_slots = models.JSONField(default=list, blank=True)
    legacy_id = models.PositiveIntegerField(null=True, blank=True, unique=True, editable=False)
    members = models.ManyToManyField(Operator, related_name="member_awards", blank=True)
    managers = models.ManyToManyField(Operator, related_name="managed_awards", blank=True)

    def __str__(self):
        return self.name

    def band_plan(self):
        return activity_policy.band_plan(self, BAND_MODES)

    def allows(self, band, mode):
        return mode in self.band_plan().get(band, ())


class AwardImage(models.Model):
    # Keep binary data out of award lists and the one-second activity polling.
    award = models.OneToOneField(Award, on_delete=models.CASCADE, related_name='picture')
    data = models.BinaryField()
    content_type = models.CharField(max_length=30)


class Reservation(models.Model):
    sync_seen_at = models.DateTimeField(null=True, editable=False)
    sync_hz = models.PositiveBigIntegerField(null=True, editable=False)
    award = models.ForeignKey(Award, on_delete=models.PROTECT)
    operator = models.ForeignKey(Operator, on_delete=models.PROTECT)
    band = models.CharField(max_length=10, choices=[(x, x) for x in BANDS])
    mode = models.CharField(max_length=10, choices=[(x, x) for x in MODES])
    started_at = models.DateTimeField()
    ended_at = models.DateTimeField(null=True, blank=True)
    released_by = models.ForeignKey(Operator, null=True, blank=True, on_delete=models.PROTECT, related_name="released_reservations")
    legacy_history_id = models.PositiveIntegerField(null=True, blank=True, unique=True, editable=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["award", "band", "mode"], condition=Q(ended_at__isnull=True), name="one_active_reservation_per_slot"),
            models.UniqueConstraint(fields=["award", "operator"], condition=Q(ended_at__isnull=True), name="one_active_reservation_per_operator_award")]
        ordering = ["-started_at"]


class Announcement(models.Model):
    title = models.CharField(max_length=200)
    content = models.TextField(max_length=2000)
    # The original can name an environment-based admin without an operator row.
    created_by = models.CharField(max_length=150)
    created_at = models.DateTimeField(default=timezone.now)
    is_active = models.BooleanField(default=True)
    legacy_id = models.PositiveIntegerField(null=True, blank=True, unique=True, editable=False)

    class Meta:
        ordering = ['-created_at', '-pk']


class AnnouncementRead(models.Model):
    announcement = models.ForeignKey(Announcement, on_delete=models.CASCADE, related_name='reads')
    operator = models.ForeignKey(Operator, on_delete=models.CASCADE)
    read_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['announcement', 'operator'], name='one_announcement_read_per_operator')]


class DXClusterConfig(models.Model):
    enabled = models.BooleanField(default=False)
    host = models.CharField(max_length=253, blank=True)
    port = models.PositiveIntegerField(default=7300)


class DXSpot(models.Model):
    token = models.UUIDField(unique=True)
    award = models.ForeignKey(Award, on_delete=models.PROTECT)
    operator = models.ForeignKey(Operator, on_delete=models.PROTECT)
    spotter = models.CharField(max_length=20)
    spotted = models.CharField(max_length=20)
    frequency = models.DecimalField(max_digits=7, decimal_places=1)
    comment = models.CharField(max_length=30, blank=True)
    band = models.CharField(max_length=10)
    mode = models.CharField(max_length=10)
    endpoint = models.CharField(max_length=270)
    created_at = models.DateTimeField(default=timezone.now)
    status = models.CharField(max_length=12, default='pending')
    result = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ['-created_at', '-pk']


class QSO(models.Model):
    origin = models.CharField(max_length=16, default="ADIF", editable=False)
    @classmethod
    def activity_duplicates(cls, award):
        """Rank the full award before applying operator visibility or search filters."""
        from .logbook.django_adapter import activity_duplicates

        return activity_duplicates(cls.objects, award)

    award = models.ForeignKey(Award, on_delete=models.PROTECT, related_name='qsos')
    operator = models.ForeignKey(Operator, on_delete=models.PROTECT, related_name='qsos')
    call = models.CharField(max_length=20)
    band = models.CharField(max_length=10)
    mode = models.CharField(max_length=20)
    qso_date = models.DateField()
    time_on = models.TimeField()
    frequency = models.DecimalField(max_digits=13, decimal_places=6, null=True, blank=True)
    rst_sent = models.CharField(max_length=10, blank=True)
    rst_rcvd = models.CharField(max_length=10, blank=True)
    name = models.CharField(max_length=120, blank=True)
    qth = models.CharField(max_length=120, blank=True)
    gridsquare = models.CharField(max_length=20, blank=True)
    comment = models.CharField(max_length=255, blank=True)
    batch_id = models.UUIDField()
    live_id = models.UUIDField(null=True, unique=True, editable=False)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        indexes = [models.Index(fields=['award', 'call', 'qso_date', 'time_on', 'id'], name='qso_activity_order')]
        constraints = [models.UniqueConstraint(fields=['award', 'operator', 'call', 'qso_date', 'time_on', 'band', 'mode'], name='unique_qso_import')]
        ordering = ['-qso_date', '-time_on', '-pk']

class QSOUploadBatch(models.Model):
    token = models.UUIDField(unique=True)
    award = models.ForeignKey(Award, on_delete=models.CASCADE, related_name='qso_batches')
    operator = models.ForeignKey(Operator, on_delete=models.PROTECT)
    filename = models.CharField(max_length=255)
    parsed = models.PositiveIntegerField(default=0)
    inserted = models.PositiveIntegerField(default=0)
    duplicates = models.PositiveIntegerField(default=0)
    invalid = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(default=timezone.now)
    class Meta:
        ordering = ['-created_at', '-pk']

class SharedChatRoom(models.Model):
    key = models.CharField(max_length=16, primary_key=True)


class ChatRevision(models.Model):
    room_key = models.CharField(max_length=32, primary_key=True)
    updated_at = models.DateTimeField(auto_now=True)


class ChatMessage(models.Model):
    reply_to = models.ForeignKey('self', null=True, blank=True, on_delete=models.SET_NULL)
    system = models.BooleanField(default=False)
    activity = models.JSONField(default=dict, blank=True)

    @property
    def localized_content(self):
        from django.utils.translation import gettext
        if not self.system or not self.activity:
            return self.content
        pattern = ('%(name)s ha reservado %(band)s en %(mode)s' if self.activity['reserved']
                   else '%(name)s ha liberado %(band)s en %(mode)s')
        text = gettext(pattern) % self.activity
        if self.activity['owner']:
            text += gettext(' (reserva de %(owner)s)') % self.activity
        return text + '.'


    @property
    def author_label(self):
        return 'Sistema' if self.system else self.operator.username

    shared = models.ForeignKey(SharedChatRoom, null=True, on_delete=models.CASCADE)
    award = models.ForeignKey(Award, null=True, on_delete=models.CASCADE, related_name='chat_messages')
    operator = models.ForeignKey(Operator, on_delete=models.PROTECT)
    content = models.CharField(max_length=500)
    created_at = models.DateTimeField(default=timezone.now)
    class Meta:
        ordering = ['created_at', 'pk']


class QSOImportJob(models.Model):
    batch = models.OneToOneField(QSOUploadBatch, on_delete=models.CASCADE, related_name='job')
    payload = models.BinaryField()
    size = models.PositiveIntegerField()
    offset = models.PositiveIntegerField(default=0)
    failed = models.BooleanField(default=False)


class ChatRead(models.Model):
    shared = models.ForeignKey(SharedChatRoom, null=True, on_delete=models.CASCADE)
    award = models.ForeignKey(Award, null=True, on_delete=models.CASCADE)
    operator = models.ForeignKey(Operator, on_delete=models.CASCADE)
    last_id = models.PositiveBigIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['award', 'operator'], name='unique_chat_read'),
            models.UniqueConstraint(fields=['shared', 'operator'], name='unique_shared_chat_read')
        ]


class TelegramAccount(models.Model):
    pending = models.JSONField(default=dict, blank=True)
    operator = models.OneToOneField(Operator, on_delete=models.CASCADE)
    chat_id = models.BigIntegerField(null=True, unique=True)
    code_hash = models.CharField(max_length=64, blank=True, db_index=True)
    expires = models.DateTimeField(null=True)
    award = models.ForeignKey(Award, null=True, on_delete=models.SET_NULL)
    notifications = models.BooleanField(default=False)


class TelegramDelivery(models.Model):
    account = models.ForeignKey(TelegramAccount, on_delete=models.CASCADE)
    chat_id = models.BigIntegerField()
    message = models.ForeignKey(ChatMessage, on_delete=models.CASCADE)
    retry_at = models.DateTimeField(default=timezone.now)


class TelegramCursor(models.Model):
    offset = models.BigIntegerField(default=0)


class BackupAudit(models.Model):
    created_at = models.DateTimeField(default=timezone.now)
    actor = models.CharField(max_length=150)
    action = models.CharField(max_length=20)
    sha256 = models.CharField(max_length=64)


class QSLCard(models.Model):
    public_title = models.CharField(_("Título del evento"), max_length=100, blank=True)
    public_description = models.TextField(_("Descripción pública"), max_length=1200, blank=True)
    public_logo = models.BinaryField(blank=True, default=bytes)
    front_artwork = models.BinaryField(blank=True, default=bytes)
    layout = models.JSONField(default=dict, blank=True)
    award = models.ForeignKey(Award, on_delete=models.CASCADE, related_name='qsl_cards')
    title = models.CharField(max_length=80, blank=True)
    starts = models.DateField(null=True, blank=True)
    ends = models.DateField(null=True, blank=True)
    cumulative = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['award'], condition=models.Q(starts=None),
                                    name='qsl_one_general'),
            models.CheckConstraint(condition=(
                models.Q(starts=None, ends=None, cumulative=False) |
                models.Q(starts__isnull=False, ends__isnull=False, ends__gte=models.F('starts'))
            ), name='qsl_valid_period'),
        ]
    token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    enabled = models.BooleanField(_("Permitir descargas públicas"), default=False)
    include_duplicates = models.BooleanField(_("Incluir duplicados de actividad"), default=False)
    artwork = models.BinaryField(blank=True, default=bytes)
    horizontal = models.PositiveSmallIntegerField(_("Posición horizontal"), default=50)
    vertical = models.PositiveSmallIntegerField(_("Posición vertical"), default=94)
    downloads = models.PositiveBigIntegerField(default=0, editable=False)


class QSLDownloadDay(models.Model):
    card = models.ForeignKey(QSLCard, on_delete=models.CASCADE, related_name='daily_downloads')
    day = models.DateField()
    pdf = models.PositiveBigIntegerField(default=0)
    front = models.PositiveBigIntegerField(default=0)
    back = models.PositiveBigIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['card', 'day'], name='unique_qsl_download_day')]


class Diploma(models.Model):
    rules = models.JSONField(default=dict, blank=True)
    days = models.PositiveIntegerField(_("Días UTC distintos"), default=1)
    pairs = models.PositiveIntegerField(_("Combinaciones banda/modo"), default=1)
    points = models.PositiveIntegerField(_("Puntos mínimos"), default=0)
    per_qso = models.PositiveSmallIntegerField(_("Por QSO válido"), default=1)
    per_day = models.PositiveSmallIntegerField(_("Por día UTC distinto"), default=0)
    per_pair = models.PositiveSmallIntegerField(_("Por combinación banda/modo"), default=0)
    ranking = models.BooleanField(_("Publicar clasificación por indicativo"), default=False)
    layout = models.JSONField(default=dict, blank=True)
    award = models.ForeignKey(Award, on_delete=models.CASCADE, related_name='diplomas')
    name = models.CharField(_("Categoría"), max_length=60)
    minimum = models.PositiveIntegerField(_("QSOs válidos"), default=1)
    bands = models.PositiveSmallIntegerField(_("Bandas distintas"), default=1)
    modes = models.PositiveSmallIntegerField(_("Modos distintos"), default=1)
    artwork = models.BinaryField(blank=True, default=bytes)
    enabled = models.BooleanField(_("Publicar categoría"), default=False)

    class Meta:
        ordering = ['minimum', 'bands', 'modes', 'name']
        constraints = [models.UniqueConstraint(fields=['award', 'name'], name='unique_diploma_category')]


class DiplomaIssue(models.Model):
    diploma = models.ForeignKey(Diploma, on_delete=models.PROTECT, related_name='issues')
    call = models.CharField(max_length=20)
    serial = models.PositiveIntegerField()
    token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    issued_at = models.DateTimeField(default=timezone.now)
    downloads = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['diploma', 'call'], name='unique_diploma_call'),
            models.UniqueConstraint(fields=['diploma', 'serial'], name='unique_diploma_serial'),
        ]


class RequestCounter(models.Model):
    """Short-lived shared quota. The key is an HMAC, never a raw address or username."""
    key = models.CharField(max_length=64, primary_key=True)
    expires_at = models.DateTimeField(db_index=True)
    attempts = models.PositiveIntegerField(default=0)


class RenderTicket(models.Model):
    """The primary key orders waiting downloads. No contact or document data."""
    tracking_key = models.CharField(max_length=64, blank=True, default='', editable=False)
    expires_at = models.DateTimeField(db_index=True)


class SecurityEvent(models.Model):
    """Snapshot labels survive renames. Never persist credentials or session keys."""

    created = models.DateTimeField(auto_now_add=True)
    kind = models.CharField(max_length=32)
    actor = models.CharField(max_length=150)
    operator_id = models.BigIntegerField(null=True)
    target = models.CharField(max_length=150, blank=True)
    detail = models.CharField(max_length=255, blank=True)

    class Meta:
        indexes = [models.Index(fields=['kind', 'operator_id', 'id'])]


class SyncDevice(models.Model):
    id = models.BigAutoField(primary_key=True)
    family = models.UUIDField(unique=True, editable=False)
    label = models.CharField(max_length=64, blank=True)
    seen = models.DateTimeField()
    operator = models.ForeignKey(Operator, on_delete=models.CASCADE)
    last_qso = models.ForeignKey(QSO, null=True, on_delete=models.SET_NULL)


class SyncDeletion(models.Model):
    """Prevent delayed retries from recreating a deliberately removed contact."""
    live_id = models.UUIDField(primary_key=True, serialize=False)
    operator = models.ForeignKey(Operator, on_delete=models.CASCADE)
    award = models.ForeignKey(Award, on_delete=models.CASCADE)
    deleted_at = models.DateTimeField(auto_now_add=True)
