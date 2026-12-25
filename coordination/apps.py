from django.apps import AppConfig


class CoordinationConfig(AppConfig):
    name = 'coordination'

    def ready(self):
        from . import security  # noqa: F401
