from unittest import TestCase

from fastapi.testclient import TestClient

from backend.main import app


class AppSmokeTest(TestCase):
    def test_frontend_and_health_endpoint(self) -> None:
        with TestClient(app) as client:
            health = client.get("/api/health")
            page = client.get("/")

        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.json(), {"status": "ok", "phase": "0"})
        self.assertEqual(page.status_code, 200)
        self.assertIn("Grey Cell Fodder", page.text)
