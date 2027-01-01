<p align="center">
  <img src="static/quendaward.svg" width="104" height="104" alt="QuendAward">
</p>

<h1 align="center">QuendAward Plus</h1>

<p align="center"><strong>Special callsign coordination for amateur radio teams</strong></p>

When several operators share a special callsign, QuendAward Plus shows who is on each band and mode. Reserve a free slot, announce your activity and add your contacts to the event logbook.

![Django](https://img.shields.io/badge/Django-5.2-092E20?logo=django)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-17-4169E1?logo=postgresql&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)
[![License](https://img.shields.io/badge/License-GPLv3%2B-blue.svg)](LICENSE)

Plus is the Django edition of [QuendAward](https://github.com/dgarcoe/QuendAward). It runs independently of the original Streamlit application.

[v1.0.0 release notes](CHANGELOG.md) · [Quick start](#quick-start) · [Guía en castellano](docs/operacion.md) · [Authentik](docs/authentik.md) · [DX Cluster](docs/dx-cluster.md)

---

## ✨ Features

| Feature | What you can do |
| --- | --- |
| 📊 Activity dashboard | See available, occupied and disabled slots on an automatically refreshed grid, including on mobile. |
| 🔒 Reservations | Confirm a reservation, switch slots or release your position. Each operator can hold one slot per special callsign. |
| 🏆 Special callsigns | Set event dates, managers, members, artwork, QRZ links and permitted band/mode combinations. |
| 🏆 [Award certificates](docs/diplomas.md) | Choose QSO counts or points and set a target for each category. Visitors can check progress and download numbered PDFs with QR verification. |
| ✉️ [Electronic QSL](docs/qsl.md) | Publish two-sided QSL cards for the whole event or specific UTC dates. Track JPG and PDF downloads per design. |
| 📋 QSO logbook | Import ADIF files in the background, track progress, apply configurable duplicate rules and export filtered contacts. |
| 📈 Statistics | Compare operating time by operator, band and mode. Explore QSO totals, UTC activity and DXCC entities. |
| 🌍 [Contact map and reports](docs/informes.md) | Explore Maidenhead locations and estimated DXCC positions. Save a chart or dashboard as PNG, all charts as ZIP, or the full activity report as PDF. |
| 💬 Chat | Reply to messages in general, administrator and active callsign rooms. Track unread messages. |
| 📢 Announcements | Publish notices and track which ones you have read. |
| 📡 DX Cluster | Review the spotter and confirm a spot before sending it. |
| 🤖 Telegram | Check activity, reserve or release a slot and receive notifications. |
| 🔑 Accounts | Manage operators locally or connect Authentik for single sign-on and provisioning. |
| 💾 Backups | Download PostgreSQL backups and rehearse a restore in an isolated container. |

---

<a id="quick-start"></a>

## 🚀 Quick start

### Docker Compose

For a **fresh installation**, install Docker with Compose and prepare an HTTPS reverse proxy. If you are moving from Streamlit, read the [migration guide](docs/operacion.md#importación-de-una-copia-de-quendaward) **before creating any users**.

```sh
git clone https://github.com/dgarcoe/QuendAward_Plus.git
cd QuendAward_Plus
cp .env.example .env
```

Edit `.env` using the settings below. For an external Nginx container on `ea1rfi-network`, set `DEPLOY_PROXY=1` and optionally `DEPLOY_NGINX_CONTAINER=nginx`. See the [deployment guide](docs/operacion.md) for LDAP, Telegram and backups. Use Bash and Docker Compose v2 with `--wait` support.

```sh
./deploy.sh start
./deploy.sh compose run --rm web python manage.py createsuperuser
./deploy.sh status
# Subsequent upgrades (update includes git pull --ff-only)
./deploy.sh backup && ./deploy.sh update
```

With Nginx on the host, forward requests to `http://127.0.0.1:8001`. Open your public HTTPS URL and sign in with the superuser you created. For development without Docker, follow the [Python and SQLite setup](docs/operacion.md#arranque-local).

### Verify and restore a database backup

An active superuser or an authorized coordinator can download a PostgreSQL archive from Administration → Backups. Select a file there to compare its SHA-256 with recorded downloads and restores locally in a secure browser. The browser reads the entire file into memory. An unknown hash can also mean the file was created with the CLI or on another installation. A matching hash does not test restoration.

Use only trusted QuendAward Plus archives. Restoring SQL can execute code with database privileges. Keep Authentik, environment files, private keys and certificates backed up separately. Ensure sufficient space for an extra database, the temporary rehearsal and the safety dump. Use a maintenance window, stop external writers and keep the deployment configuration unchanged during recovery.

```bash
# Optional isolated PostgreSQL rehearsal only
sh deploy/restore-rehearsal.sh "$HOME/my-backup.dump"
# Interactive recovery on the Docker host with the current application image
./deploy.sh restore "$HOME/my-backup.dump"
```

The command rehearses the archive in a disposable container, restores a staging database and migrates it before showing both sets of counts. Anything except **RESTAURAR** cancels the switch. Confirmation replaces all Plus data, including accounts and permissions, and clears Django sessions. Check synchronized identities, device grants and pending jobs after recovery.

The script pauses the application services, writes a safety dump under `~/quendaward-backups/` and swaps database names in a transaction. It retains the previous database as `qa_previous_...`. Keep both protected. If startup fails after the switch, the restored database remains active. Check `./deploy.sh status` and logs before retrying startup. To revert, use the same restore command with the printed safety dump. Remove retained databases manually only after verifying recovery.

## ⚙️ Configuration

Start with [`.env.example`](.env.example). Keep the populated file private.

| Variable | Value |
| --- | --- |
| `DJANGO_SECRET_KEY`, `POSTGRES_PASSWORD` | Generate a different random secret for each, for example by running `openssl rand -hex 32` twice. |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated hostnames, such as `ea1rfi.es`. |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | HTTPS origins without a path, such as `https://ea1rfi.es`. |
| `DJANGO_URL_PREFIX` | Leave empty at the domain root or set to `/quendaward` for a subpath. |
| `DJANGO_DEBUG` | Keep at `0` in production. |
| `TRUST_PROXY` | Set to `1` only behind a trusted proxy that overwrites `X-Forwarded-Proto`. |

For a subpath deployment, Nginx must strip the prefix before forwarding requests. See the [Spanish operations guide](docs/operacion.md) for the full example, upgrades, backups and recovery.

---

## 💬 Real-time chat

Compose runs Eclipse Mosquitto on a private network. Django stores messages in PostgreSQL and sends updates to browsers over Server-Sent Events. No public MQTT port is required.

## 📡 DX Cluster spotting

Configure the node in **Administration → DX Cluster**. Set `DX_CLUSTER_PASSWORD` only if the node requires it. Open DX Cluster from the Activity header to review and send a spot. [Setup and troubleshooting](docs/dx-cluster.md).

## 🤖 Telegram bot

Create a bot with BotFather, set `TELEGRAM_BOT_TOKEN` and `TELEGRAM_BOT_USERNAME` without the leading `@`, set `DEPLOY_TELEGRAM=1`, then start one bot instance.

```sh
./deploy.sh start
```

Link your account under **Settings → Telegram**. Try `/blocks`, `/myblocks`, `/block 20m SSB` or `/unblock`. Use a separate bot if the Streamlit version is still running.

## 🔑 Authentik

For the native callsign/password form and independent sessions, use [LDAPS and SCIM](docs/ldap.md). The optional Compose override runs a private LDAP outpost.

Local accounts work by default. Optional OIDC handles sign-in and SCIM provisions or deactivates operators. Existing callsigns require a verified identity link. Permissions remain in Plus. Keep a separate local staff account for Django administration at `/admin/`. External operator sign-in excludes staff and superusers. Use the coordinator role for application-wide management.

The [standalone Authentik deployment](compose.authentik.yaml) has its own database. Follow the [SSO and provisioning guide](docs/authentik.md) to connect Plus or add a second application such as Wagtail.

---

## 📻 Supported bands and modes

**Bands:** 160m, 80m, 60m, 40m, 30m, 20m, 17m, 15m, 12m, 10m, 8m, 6m, 2m, 70cm and SAT.

**Modes:** SSB, CW, FM, FT8, FT4 and RTTY.

The event manager can restrict individual combinations within the supported band plan.

## 🔐 User roles

| Role | Responsibilities |
| --- | --- |
| Operator | Reserve and release personal slots, chat and log contacts. |
| Callsign manager | Manage assigned events, members and band plans, and review the consolidated logbook. |
| Global coordinator | Manage operators, events and announcements, and release another operator’s reservation. |
| Django superuser | Administer the installation, technical accounts, identity links and backups. |

## 📖 Running an activation

Use the sidebar to move between sections. On mobile, open the menu to switch views. The dashboard remembers your selected callsign during the session while it remains available. Your active slot is highlighted in red with an elapsed timer above the grid.

1. **Administrator:** create operator accounts or provision them through Authentik. There is no public registration.
2. **Coordinator:** create the special callsign and assign managers.
3. **Manager:** check the event dates, access list and allowed cells in the band plan.
4. **Operator:** select the callsign, choose a free cell and confirm. Switching to another free cell releases your previous slot for that callsign.
5. **After operating:** release the slot and upload your ADIF file. Check the logbook for contacts and the activation statistics for operating time.

## ✉️ Date-specific QSL cards

Keep one general card for the event and add special designs for individual days or date ranges. All cards share the same public link. The **UTC date of each QSO** determines which card it appears on, even for contacts imported before you created the design.

1. Open the special callsign’s **QSL** editor and save both sides of the general card.
2. Select **New date-specific design** to copy the saved artwork and layout into a private draft. Enter a name and a start date. Leave the end date blank for one day. Ranges include both dates and cannot overlap, even in drafts.
3. Choose whether the special contacts also appear on the general card. Edit the artwork, preview the PDF and save.
4. Enable downloads on the general card to open the public page, then enable each special design you want to publish. Test the link in a private browser window.

For example, a station works the event on June 22, 23 and 24. June 23 has an anniversary card.

| Mode | General card | Anniversary card |
| --- | --- | --- |
| Exclusive (default) | June 22 and 24 | June 23 |
| Cumulative | June 22, 23 and 24 | June 23 |

**Public lookup and privacy.** With only the general card published, visitors see contacts for the date they enter. Once a special design is published, anyone who knows the callsign and one eligible QSO date can view all available cards for that callsign across the event, including contact dates, times and signal reports.

Existing cards keep their public links and download history as the general design after migration `0038_qsl_periods`. See the [QSL guide](docs/qsl.md) for duplicate handling, download statistics and how to withdraw a design.

## 🌍 Languages

English, Español and Galego. After signing in, choose your language in the navigation menu. Telegram uses the same operator preference.

## 🧩 Architecture

QuendAward Plus is a **modular Django monolith**. It uses hexagonal architecture selectively where business rules benefit from independent tests. Django handles HTTP, permissions, transactions and persistence. The web app and background workers share PostgreSQL.

For example, the web interface and Telegram use the same reservation rules. The Django adapter locks the relevant records and commits the change. Both entry points enforce the same one-slot-per-operator rule.

| Area | Where to start |
| --- | --- |
| Reservations | [Domain rules](coordination/reservations/domain.py), [use case](coordination/reservations/application.py) and [Django adapter](coordination/reservations/django_adapter.py) |
| Logbook | [ADIF processing](coordination/logbook/importing.py) and [activity duplicate rules](coordination/logbook/domain.py). Exact import conflicts are handled separately by the database. |
| Diplomas and QSLs | [Scoring and eligibility](coordination/diploma_scoring.py), [document delivery](coordination/documents/application.py) and [issue storage](coordination/documents/django_adapter.py) |
| External services | Independent transports for [Telegram](coordination/telegram_transport.py), [MQTT](coordination/mqtt_transport.py) and [DX Cluster](coordination/dx_transport.py) |
| Access | [External identities](coordination/identity_access.py) and [special callsign permissions](coordination/award_access.py) |

## 📁 Project structure

For module ownership and local testing, see the [architecture and development guide](docs/arquitectura.md). For updates, recovery checks and troubleshooting, see the [maintenance guide](docs/mantenimiento.md). Both guides are in Spanish.

| Path | Contents |
| --- | --- |
| [coordination/](coordination/) | Django models, views, services, management commands and tests |
| [config/](config/) | Django settings, URLs and ASGI entry point |
| [templates/](templates/) and [static/](static/) | Interface and browser assets |
| [locale/](locale/) | Translation catalogs |
| [deploy/](deploy/) and [docs/](docs/) | Deployment examples, restore tools and guides |

## 🔄 Migrating from QuendAward

The legacy importer covers operators, callsigns, membership, reservations, activity history and announcements. It **does not migrate QSO logs, chat history, Telegram links or DX Cluster settings**. Keep the original database and test with a read-only copy. See the [import procedure](docs/operacion.md#importación-de-una-copia-de-quendaward) and [operating rules](docs/revision-fases-1-2.md).

## 📄 License

[GNU General Public License v3.0 or later](LICENSE).

## Download queue and load testing

Apply migration 0044 and refresh static assets when upgrading. Public QSL and diploma downloads show the number of waiting requests ahead when PostgreSQL can identify the session. Active renders are excluded. The browser retries a full queue up to three times, respecting Retry-After. A rate limit (429) requires a manual retry. Stopping the wait may leave an accepted render running.

After rebuilding and starting the web image, run `bash deploy/test-downloads.sh` off-peak. It uses disposable containers on a private network with synthetic data (10,000 QSOs), two web workers and PostgreSQL 17. It shares host resources (up to 2 CPUs and 1 GiB for the app and 1 CPU and 512 MiB for PostgreSQL). It samples CPU and RAM, reports latency and retries, and checks 148 PDFs, counters and queue cleanup. It bypasses nginx and does not simulate browser polling.

## 👨‍💻 Author

**Daniel García Coego (EA1RFI)**

## 🤝 Contributing

Issues and pull requests are welcome. Run the [Django checks and tests](docs/operacion.md#validación) before submitting changes. Use PostgreSQL to exercise concurrent reservations and an isolated MQTT broker for live chat tests. The [development guide](docs/arquitectura.md) also explains how to test the core rules without Django and run the optional logbook benchmark with 1,000 and 10,000 QSOs.
