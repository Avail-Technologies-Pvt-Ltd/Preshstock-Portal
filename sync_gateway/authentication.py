from django.utils import timezone
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed
from companies.models import Terminal, hash_token


class TerminalPrincipal:
    def __init__(self, terminal: Terminal):
        self.terminal = terminal
        self.is_authenticated = True


class TerminalTokenAuthentication(BaseAuthentication):
    def authenticate(self, request):
        raw_token = request.headers.get("x-device-token") or request.META.get("HTTP_X_DEVICE_TOKEN")
        if not raw_token:
            return None

        terminal = (
            Terminal.objects.select_related("branch")
            .filter(api_token_hash=hash_token(raw_token), branch__is_active=True)
            .first()
        )
        if not terminal:
            raise AuthenticationFailed("Invalid or inactive device token.")

        terminal.last_seen_at = timezone.now()
        terminal.save(update_fields=["last_seen_at"])
        return (TerminalPrincipal(terminal), terminal)
