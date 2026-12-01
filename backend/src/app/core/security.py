"""Protecciones de la API local, que no tiene usuarios ni contraseñas.

- Solo responde a los hosts de `ALLOWED_HOSTS` (por omisión `localhost` y `127.0.0.1`). Frena el
  DNS rebinding: una página que apunta su dominio a 127.0.0.1 llega con su propio `Host`.
- Rechaza las peticiones que modifican datos (POST, PUT, PATCH, DELETE) cuyo `Origin` no es el
  mismo sitio. Los navegadores mandan `Origin` en esas peticiones, así que otra página abierta en
  el navegador no puede, por ejemplo, lanzar «Actualizar ahora». Sin `Origin` (curl, scripts) no
  hay una página de por medio y se deja pasar.
"""

from collections.abc import Sequence
from urllib.parse import urlsplit

from fastapi import FastAPI
from starlette.datastructures import Headers
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Receive, Scope, Send

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


class SameOriginMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["method"] not in SAFE_METHODS:
            headers = Headers(scope=scope)
            origin = headers.get("origin")
            if origin is not None and urlsplit(origin).netloc != headers.get("host"):
                response = PlainTextResponse("Origen no permitido", status_code=403)
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)


def protect(app: FastAPI, allowed_hosts: Sequence[str]) -> None:
    app.add_middleware(SameOriginMiddleware)
    # El último middleware agregado es el primero en correr: el host se valida antes.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(allowed_hosts))
