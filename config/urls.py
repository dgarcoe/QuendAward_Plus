from django.contrib import admin
from django.urls import path
from coordination import views, control
urlpatterns = [
    path("control/", control.panel, name="control"),
    path("control/operators/<int:pk>/", control.edit_operator, name="operator-edit"),
    path("control/operators/<int:pk>/password/", control.password, name="operator-password"),
    path("awards/<int:pk>/state/", views.activity_state, name="activity-state"),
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
