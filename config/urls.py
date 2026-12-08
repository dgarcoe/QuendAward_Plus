from django.contrib import admin
from django.urls import path
from coordination import views
urlpatterns = [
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
