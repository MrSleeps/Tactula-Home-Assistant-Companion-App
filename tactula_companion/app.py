"""Minimal ingress-only Companion service."""
import logging
import os
import time
from pathlib import Path

from aiohttp import web

VERSION = "0.1.0"
ROOT = Path(__file__).resolve().parent
INGRESS_IP = "172.30.32.2"


def create_app(local_test=False):
    started = time.monotonic()

    @web.middleware
    async def ingress_only(request, handler):
        # Trust the actual socket peer, never forwarded headers.
        if not local_test and request.remote != INGRESS_IP:
            raise web.HTTPForbidden()
        response = await handler(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; style-src 'self'; script-src 'none'; "
            "base-uri 'none'; form-action 'none'"
        )
        return response

    async def dashboard(request):
        return web.Response(text=(ROOT / "dashboard.html").read_text(), content_type="text/html")

    async def stylesheet(request):
        return web.Response(text=(ROOT / "style.css").read_text(), content_type="text/css")

    async def health(request):
        return web.json_response({"status": "ok", "version": VERSION,
                                  "api_version": 1, "uptime_seconds": int(time.monotonic() - started),
                                  "device_pairing": False})

    app = web.Application(middlewares=[ingress_only], client_max_size=64 * 1024)
    app.router.add_get("/", dashboard)
    app.router.add_get("/style.css", stylesheet)
    app.router.add_get("/api/v1/health", health)
    return app


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    local_test = os.getenv("TACTULA_LOCAL_TEST") == "1"
    if local_test:
        logging.warning("Local test mode: ingress restriction disabled")
    logging.info("Tactula Companion %s starting", VERSION)
    web.run_app(create_app(local_test), host="0.0.0.0", port=8099, access_log=None)
