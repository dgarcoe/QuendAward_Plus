from django.conf import settings
from django.utils.deprecation import MiddlewareMixin


class PublicPathMiddleware(MiddlewareMixin):
    """Restore the public request path after Nginx strips the mount point."""

    def process_request(self, request):
        if settings.FORCE_SCRIPT_NAME and hasattr(request, 'scope'):
            # ASGIRequest takes path verbatim from Uvicorn. Django has already
            # derived path_info for URL resolution. Keep that internal path intact.
            request.path = settings.FORCE_SCRIPT_NAME.rstrip('/') + request.path_info
