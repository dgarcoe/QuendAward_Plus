"""Application routes. Keep UUID card links ahead of the callsign catch-all."""

from django.urls import path

from . import (
    announcements,
    backups,
    chat,
    control,
    diplomas,
    dx_cluster,
    languages,
    oidc,
    qsl,
    scim,
    telegram,
)
from .web import accounts, activity, awards, logbook, reservations

urlpatterns = [
    # Accounts and identity
    path('settings/', accounts.settings_view, name='settings'),
    path('accounts/login/', accounts.OperatorLoginView.as_view(), name='login'),
    path('accounts/logout/', accounts.logout_view, name='logout'),
    path('accounts/oidc/login/', oidc.start, name='oidc-start'),
    path('accounts/oidc/callback/', oidc.callback, name='oidc-callback'),
    path('scim/v2/Users', scim.users),
    path('scim/v2/Users/<int:pk>', scim.users),
    path('language/', languages.choose, name='choose-language'),
    path('settings/telegram/', telegram.configure, name='telegram-config'),
    # Activity and logbook
    path('awards/<int:pk>/state/', activity.activity_state, name='activity-state'),
    path('', activity.dashboard, name='dashboard'),
    path('awards/<int:pk>/statistics/', activity.statistics, name='statistics'),
    path('awards/<int:pk>/', activity.award_detail, name='award'),
    path('awards/<int:pk>/reserve/', reservations.reserve_view, name='reserve'),
    path('reservations/<int:pk>/release/', reservations.release_view, name='release'),
    path('awards/<int:pk>/qsos/', logbook.qso_log, name='qso-log'),
    path('awards/<int:pk>/qsos/progress/<uuid:token>/', logbook.qso_progress, name='qso-progress'),
    path('awards/<int:pk>/qsos/clear/', logbook.qso_clear, name='qso-clear'),
    path('awards/<int:pk>/qsos/export/', logbook.qso_export, name='qso-export'),
    path(
        'awards/<int:pk>/qsos/batches/<uuid:token>/delete/',
        logbook.qso_batch_delete,
        name='qso-batch-delete',
    ),
    path('control/dx-cluster/', dx_cluster.configure, name='dx-config'),
    path('awards/<int:pk>/spot/', dx_cluster.submit, name='dx-spot'),
    # Management
    path('manage/<int:pk>/review/', awards.award_review, name='award-review'),
    path('awards/<int:pk>/image/', awards.award_image, name='award-image'),
    path('manage/', awards.manage_awards, name='manage-awards'),
    path('manage/<int:pk>/', awards.manage_awards, name='manage-award'),
    path('control/', control.panel, name='control'),
    path('control/operators/<int:pk>/', control.edit_operator, name='operator-edit'),
    path('control/operators/<int:pk>/password/', control.password, name='operator-password'),
    path('control/operators/<int:pk>/revoke/', control.revoke_sessions, name='operator-revoke'),
    path('control/backups/', backups.backups, name='backups'),
    # Diplomas and QSL cards
    path('ranking/diploma/<int:category_id>/', diplomas.ranking, name='diploma-ranking'),
    path('manage/<int:pk>/diplomas/', diplomas.manage, name='diploma-manage'),
    path('manage/<int:pk>/diplomas/<int:category_id>/', diplomas.manage, name='diploma-edit'),
    path('verify/diploma/<uuid:token>/', diplomas.verify, name='diploma-verify'),
    path('diplomas-id/<int:pk>/', diplomas.public, name='diploma-id'),
    path('diplomas/<path:callsign>/', diplomas.public, name='diploma-public'),
    path('manage/<int:pk>/qsl/', qsl.design, name='qsl-design'),
    path('qsl/<uuid:token>/', qsl.public, name='qsl-public'),
    path('qsl/<path:callsign>/', qsl.public, name='qsl-callsign'),
    # Communication
    path('announcements/', announcements.index, name='announcements'),
    path('announcements/read-all/', announcements.mark_read, name='announcement-read-all'),
    path('announcements/<int:pk>/read/', announcements.mark_read, name='announcement-read'),
    path('notifications/', announcements.notifications, name='notifications'),
    path('control/announcements/', announcements.manage, name='announcement-manage'),
    path(
        'control/announcements/<int:pk>/<str:operation>/',
        announcements.action,
        name='announcement-action',
    ),
    path('chat/<slug:pk>/', chat.index, name='chat-room'),
    path('chat/<slug:pk>/moderate/', chat.moderate, name='chat-moderate'),
    path('chat/<slug:pk>/state/', chat.state, name='chat-room-state'),
    path('chat/<slug:pk>/events/', chat.events, name='chat-room-events'),
    path('chat/<slug:pk>/read/', chat.read, name='chat-room-read'),
    path('awards/<int:pk>/chat/state/', chat.state, name='chat-state'),
    path('awards/<int:pk>/chat/events/', chat.events, name='chat-events'),
    path('awards/<int:pk>/chat/read/', chat.read, name='chat-read'),
    path('awards/<int:pk>/chat/', chat.index, name='chat'),
]
