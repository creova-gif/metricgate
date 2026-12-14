from metricgate import healthcheck


def test_healthcheck() -> None:
    assert healthcheck() == "ok"
