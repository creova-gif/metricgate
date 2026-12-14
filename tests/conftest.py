from __future__ import annotations

import sys
from collections.abc import Generator
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
# Make the top-level `ee` package importable; it is shipped as a sibling of
# src/ and loaded dynamically by metricgate.enterprise.
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from metricgate.backends import DuckDBBackend
from metricgate.schema import SemanticLayer

FIXTURE_YAML = REPO_ROOT / "tests" / "fixtures" / "metrics.yaml"


@pytest.fixture()
def layer() -> SemanticLayer:
    return SemanticLayer.from_yaml(FIXTURE_YAML)


@pytest.fixture()
def catalog(layer: SemanticLayer) -> dict[str, set[str]]:
    return layer.catalog()


@pytest.fixture()
def backend() -> Generator[DuckDBBackend]:
    db = DuckDBBackend()
    db.execute(
        "CREATE TABLE orders (id INTEGER, org_id VARCHAR, customer_id INTEGER, "
        "amount DOUBLE, status VARCHAR, created_at DATE)"
    )
    db.execute(
        "CREATE TABLE customers (id INTEGER, org_id VARCHAR, name VARCHAR, segment VARCHAR)"
    )
    db.execute(
        "INSERT INTO orders VALUES "
        "(1, 'org-a', 1, 100.0, 'paid', '2026-01-01'),"
        "(2, 'org-a', 2, 50.0, 'pending', '2026-01-02'),"
        "(3, 'org-b', 1, 200.0, 'paid', '2026-01-03')"
    )
    db.execute(
        "INSERT INTO customers VALUES "
        "(1, 'org-a', 'Acme', 'enterprise'),"
        "(2, 'org-a', 'Beta', 'smb'),"
        "(3, 'org-b', 'Gamma', 'enterprise')"
    )
    yield db
    db.close()
