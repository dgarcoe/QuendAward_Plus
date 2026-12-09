"""One-shot, atomic import into an empty destination. Source is strictly read-only."""
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils.dateparse import parse_date, parse_datetime
from coordination.models import Operator, Award, AwardImage, Reservation, Announcement, AnnouncementRead
from coordination.award_media import validate_image


def timestamp(value):
    result = parse_datetime(value or "")
    if result is None:
        raise CommandError(f"Invalid legacy timestamp: {value!r}")
    return result.replace(tzinfo=timezone.utc) if result.tzinfo is None else result


def date(value):
    if not value:
        return None
    result = parse_date(value)
    if result is None:
        raise CommandError(f"Invalid legacy date: {value!r}")
    return result


class Command(BaseCommand):
    help = "Import operators, awards, rosters and reservation history from a legacy SQLite backup (dry run by default)."

    def add_arguments(self, parser):
        parser.add_argument("source")
        parser.add_argument("--apply", action="store_true", help="Commit to the destination database")

    def handle(self, *args, **options):
        source = Path(options["source"]).resolve()
        if not source.is_file():
            raise CommandError("Source file does not exist")
        try:
            with sqlite3.connect(source.as_uri() + "?mode=ro", uri=True) as conn:
                conn.row_factory = sqlite3.Row
                self.import_data(conn, options["apply"])
        except CommandError:
            raise
        except Exception as exc:
            raise CommandError(f"Import rolled back: {exc}") from exc

    @transaction.atomic
    def import_data(self, conn, apply):
        if Operator.objects.exists() or Award.objects.exists() or Reservation.objects.exists() or Announcement.objects.exists():
            raise CommandError("Destination must be empty, including users. Import before createsuperuser; reruns are refused.")
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        required = {"operators", "awards", "award_members", "award_managers", "band_mode_blocks", "block_history"}
        if not required <= tables:
            raise CommandError(f"Missing source tables: {sorted(required - tables)}")
        users, awards = {}, {}
        for row in conn.execute("SELECT * FROM operators"):
            user = Operator(username=row["callsign"], operator_name=row["operator_name"], is_coordinator=bool(row["is_admin"]))
            user.set_unusable_password()
            user.full_clean()
            user.save()
            users[row["callsign"].upper()] = user
        for row in conn.execute("SELECT * FROM awards"):
            award = Award(name=row["name"], description=row["description"] or "", legacy_id=row["id"],
                is_active=bool(row["is_active"]), is_restricted=bool(row["is_restricted"]),
                start_date=date(row["start_date"]), end_date=date(row["end_date"]))
            if 'qrz_link' in row.keys():
                award.qrz_link = row['qrz_link'] or ''
            award.full_clean()
            award.save()
            if 'image_data' in row.keys() and row['image_data']:
                content_type = validate_image(row['image_data'])
                AwardImage.objects.create(award=award, data=row['image_data'], content_type=content_type)
            awards[row["id"]] = award
        for table, field in [("award_members", "members"), ("award_managers", "managers")]:
            for row in conn.execute(f"SELECT * FROM {table}"):
                getattr(awards[row["award_id"]], field).add(users[row["operator_callsign"].upper()])
        active = {}
        for row in conn.execute("SELECT * FROM band_mode_blocks"):
            key = (row["award_id"], row["operator_callsign"].upper(), row["band"], row["mode"])
            reservation = Reservation(award=awards[key[0]], operator=users[key[1]], band=key[2], mode=key[3], started_at=timestamp(row["blocked_at"]))
            reservation.full_clean()
            reservation.save()
            active[key] = reservation
        for row in conn.execute("SELECT * FROM block_history"):
            key = (row["award_id"], row["operator_callsign"].upper(), row["band"], row["mode"])
            if not row["unblocked_at"]:
                reservation = active.get(key)
                if reservation is None or reservation.legacy_history_id is not None or reservation.started_at != timestamp(row["blocked_at"]):
                    raise CommandError("Unmatched or duplicate open history record; reconcile the backup before importing")
                reservation.legacy_history_id = row["id"]
                reservation.save(update_fields=["legacy_history_id"])
            else:
                reservation = Reservation(award=awards[key[0]], operator=users[key[1]], band=key[2], mode=key[3],
                    started_at=timestamp(row["blocked_at"]), ended_at=timestamp(row["unblocked_at"]), legacy_history_id=row["id"])
                if reservation.ended_at < reservation.started_at:
                    raise CommandError("History ends before it starts")
                reservation.full_clean()
                reservation.save()
        # Older backups may predate announcements; reject partial schemas.
        announcement_tables = {'announcements', 'announcement_reads'}
        if tables & announcement_tables and not announcement_tables <= tables:
            raise CommandError('Incomplete announcement schema in source')
        if announcement_tables <= tables:
            announcements = {}
            for row in conn.execute('SELECT * FROM announcements'):
                announcement = Announcement(title=row['title'], content=row['content'],
                    created_by=row['created_by'], created_at=timestamp(row['created_at']),
                    is_active=bool(row['is_active']), legacy_id=row['id'])
                announcement.full_clean()
                announcement.save()
                announcements[row['id']] = announcement
            for row in conn.execute('SELECT * FROM announcement_reads'):
                read = AnnouncementRead(announcement=announcements[row['announcement_id']],
                    operator=users[row['operator_callsign'].upper()], read_at=timestamp(row['read_at']))
                read.full_clean()
                read.save()
        counts = f"{len(users)} operators, {len(awards)} awards, {Reservation.objects.count()} reservations/history records, {Announcement.objects.count()} announcements, {AnnouncementRead.objects.count()} reads"
        if not apply:
            transaction.set_rollback(True)
        self.stdout.write(("APPLIED: " if apply else "DRY RUN (rolled back): ") + counts)
        self.stdout.write("Passwords disabled. QSO, chat, settings and Telegram links are NOT imported by this phase.")
