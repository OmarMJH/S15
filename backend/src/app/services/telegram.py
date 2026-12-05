"""Notificaciones por Telegram (PLAN.md 6.7, entregable 3.2).

Opcional: con `TELEGRAM_BOT_TOKEN` y `TELEGRAM_CHAT_ID` en `.env`, cada revisión de alertas
manda un mensaje con los avisos nuevos. Sin ellas, los avisos quedan solo en la app.

El token va en la URL de la API de Telegram, así que nunca se registra ni se guarda: los errores
solo dicen el tipo de falla de red o la descripción que devuelve Telegram (sin la URL).
"""

from dataclasses import dataclass

import httpx2

from app.core.config import Settings

API_URL = "https://api.telegram.org"
# Límite de Telegram por mensaje.
MAX_CHARS = 4096
TIMEOUT = 15.0


class TelegramError(Exception):
    """No se pudo mandar el mensaje. El texto es seguro de mostrar (sin el token)."""


@dataclass(frozen=True)
class Telegram:
    token: str
    chat_id: str
    client: httpx2.Client | None = None

    def _clean(self, text: str) -> str:
        return text.replace(self.token, "***")

    def send(self, text: str) -> None:
        """Manda `text` (texto plano). Lanza `TelegramError` si Telegram no lo acepta."""
        client = self.client or httpx2.Client(timeout=TIMEOUT)
        try:
            response = client.post(
                f"{API_URL}/bot{self.token}/sendMessage",
                json={
                    "chat_id": self.chat_id,
                    "text": text[:MAX_CHARS],
                    "disable_web_page_preview": True,
                },
            )
        except httpx2.HTTPError as exc:
            # `from None`: la excepción original puede traer la URL con el token.
            raise TelegramError(f"falla de red ({type(exc).__name__})") from None
        finally:
            if self.client is None:
                client.close()
        if response.status_code == 200:
            return
        try:
            description = response.json().get("description")
        except (ValueError, AttributeError):
            description = None
        detail = f": {self._clean(str(description))}" if description else ""
        raise TelegramError(f"Telegram respondió {response.status_code}{detail}")


def from_settings(settings: Settings, client: httpx2.Client | None = None) -> Telegram | None:
    """Cliente configurado, o `None` si falta el token o el chat."""
    token = (settings.telegram_bot_token or "").strip()
    chat_id = (settings.telegram_chat_id or "").strip()
    if not token or not chat_id:
        return None
    return Telegram(token=token, chat_id=chat_id, client=client)
