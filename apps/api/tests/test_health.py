import sim_core
from fastapi.testclient import TestClient
from industria_api.main import app


def test_health_reports_sim_core_version() -> None:
    response = TestClient(app).get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "sim_core_version": sim_core.__version__}
