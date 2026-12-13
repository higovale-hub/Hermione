"""Tests for P2 CI/CD, PostgreSQL backups, MQTT TLS 8883, and web dashboard ADR."""

from pathlib import Path
import yaml


INFRA_DIR = Path(__file__).parent.parent
REPO_ROOT = INFRA_DIR.parent


def test_github_actions_ci_workflow_valid():
    ci_path = REPO_ROOT / ".github" / "workflows" / "ci.yml"
    assert ci_path.exists(), "CI workflow .github/workflows/ci.yml must exist"
    data = yaml.safe_load(ci_path.read_text(encoding="utf-8"))
    jobs = data.get("jobs", {})
    assert "backend-tests" in jobs
    assert "infra-tests" in jobs
    assert "flutter-tests" in jobs


def test_mosquitto_prod_tls_8883_config():
    conf_path = INFRA_DIR / "mosquitto" / "config" / "mosquitto.prod.conf"
    assert conf_path.exists(), "Production Mosquitto TLS config must exist"
    text = conf_path.read_text(encoding="utf-8")
    assert "listener 8883" in text
    assert "tls_version tlsv1.2" in text
    assert "allow_anonymous false" in text
    assert "cafile /mosquitto/certs/ca.crt" in text
    assert "certfile /mosquitto/certs/server.crt" in text
    assert "keyfile /mosquitto/certs/server.key" in text


def test_postgres_backup_and_restore_scripts_exist():
    backup_script = INFRA_DIR / "scripts" / "backup-postgres.sh"
    restore_script = INFRA_DIR / "scripts" / "restore-postgres.sh"
    cert_script = INFRA_DIR / "scripts" / "generate-mqtt-certs.sh"

    assert backup_script.exists()
    assert restore_script.exists()
    assert cert_script.exists()

    backup_text = backup_script.read_text(encoding="utf-8")
    assert "pg_dump" in backup_text
    assert "gzip -t" in backup_text
    assert "RETENTION_DAYS" in backup_text

    cert_text = cert_script.read_text(encoding="utf-8")
    assert "openssl x509" in cert_text


def test_prod_compose_includes_tls_port_and_backup_service():
    compose_path = INFRA_DIR / "docker-compose.prod.yml"
    data = yaml.safe_load(compose_path.read_text(encoding="utf-8"))
    services = data.get("services", {})

    assert "postgres-backup" in services
    assert services["postgres-backup"]["restart"] == "unless-stopped"
    assert "8883:8883" in services["mosquitto"].get("ports", [])


def test_web_dashboard_adr_exists():
    adr = REPO_ROOT / "docs" / "ADR-001-web-dashboard.md"
    assert adr.exists()
    text = adr.read_text(encoding="utf-8")
    assert "backend/static/" in text
