from django.contrib import admin
from django.urls import path
from coordination import views, control, announcements, dx_cluster
urlpatterns = [
    path('control/dx-cluster/', dx_cluster.configure, name='dx-config'),
    path('awards/<int:pk>/spot/', dx_cluster.submit, name='dx-spot'),
    path("announcements/", announcements.index, name="announcements"),
    path("announcements/read-all/", announcements.mark_read, name="announcement-read-all"),
    path("announcements/<int:pk>/read/", announcements.mark_read, name="announcement-read"),
    path("notifications/", announcements.notifications, name="notifications"),
    path("control/announcements/", announcements.manage, name="announcement-manage"),
    path("control/announcements/<int:pk>/<str:operation>/", announcements.action, name="announcement-action"),
    path("settings/", views.settings_view, name="settings"),
    path("control/", control.panel, name="control"),
    path("control/operators/<int:pk>/", control.edit_operator, name="operator-edit"),
    path("control/operators/<int:pk>/password/", control.password, name="operator-password"),
    path("awards/<int:pk>/state/", views.activity_state, name="activity-state"),
    path("awards/<int:pk>/image/", views.award_image, name="award-image"),
    path("admin/", admin.site.urls),
    path("accounts/login/", views.OperatorLoginView.as_view(), name="login"),
    path("accounts/logout/", views.logout_view, name="logout"),
    path("", views.dashboard, name="dashboard"),
    path("manage/", views.manage_awards, name="manage-awards"),
    path("manage/<int:pk>/", views.manage_awards, name="manage-award"),
    path("awards/<int:pk>/statistics/", views.statistics, name="statistics"),
    path("awards/<int:pk>/", views.award_detail, name="award"),
    path("awards/<int:pk>/reserve/", views.reserve_view, name="reserve"),
    path("reservations/<int:pk>/release/", views.release_view, name="release"),
]
