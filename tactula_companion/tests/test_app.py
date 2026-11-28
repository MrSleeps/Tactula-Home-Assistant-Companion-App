import unittest
from aiohttp.test_utils import AioHTTPTestCase
from app import create_app


class IngressTests(AioHTTPTestCase):
    async def get_application(self):
        return create_app()

    async def test_direct_access_denied(self):
        for path in ("/", "/style.css", "/api/v1/health"):
            response = await self.client.get(path, headers={"X-Forwarded-For": "172.30.32.2"})
            self.assertEqual(response.status, 403)


class LocalTests(AioHTTPTestCase):
    async def get_application(self):
        return create_app(local_test=True)

    async def test_dashboard(self):
        response = await self.client.get("/")
        self.assertEqual(response.status, 200)
        self.assertIn("Tactula Companion", await response.text())
        self.assertEqual(response.headers["Cache-Control"], "no-store")

    async def test_health(self):
        response = await self.client.get("/api/v1/health")
        self.assertEqual(response.status, 200)
        self.assertEqual((await response.json())["version"], "0.1.0")

    async def test_css(self):
        response = await self.client.get("/style.css")
        self.assertEqual(response.status, 200)
        self.assertEqual(response.content_type, "text/css")
