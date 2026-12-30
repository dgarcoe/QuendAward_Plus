"""OAuth endpoints for the public desktop client. No client registration via web."""
from django.http import JsonResponse
from django.urls import path
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET
from oauth2_provider import views
from oauth2_provider.decorators import protected_resource

app_name = "oauth2_provider"


@never_cache
@require_GET
@protected_resource(scopes=["profile"])
def me(request):
    user = request.resource_owner
    if not user or not user.is_active:
        return JsonResponse({"error": "inactive"}, status=403)
    return JsonResponse({"username": user.get_username()})


urlpatterns = [
    path("authorize/", views.AuthorizationView.as_view(), name="authorize"),
    path("token/", views.TokenView.as_view(), name="token"),
    path("revoke/", views.RevokeTokenView.as_view(), name="revoke-token"),
    path("me/", me, name="me"),
    path("sessions/", views.AuthorizedTokensListView.as_view(), name="authorized-token-list"),
    path("sessions/<slug:pk>/delete/", views.AuthorizedTokenDeleteView.as_view(),
         name="authorized-token-delete"),
]
