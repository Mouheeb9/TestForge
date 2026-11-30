"""Cas de test « API HTTP » (REQ-013) rendus par write_test_suite."""

import pytest

from server.models import TestCase
from server.tools.implementation import render_case


def _tc(**kw):
    base = {"id": "API-1", "req_ids": ["REQ-013"], "technique": "equivalence", "target": "payroll_service.api.app",
            "inputs": {"method": "POST", "path": "/payslip", "json": {"hours": 61, "rate": 20}}, "expected": 422}
    return TestCase(**(base | kw))


def test_http_status_case_renders_testclient_call():
    code = render_case(_tc())
    assert "TestClient(app).request('POST', '/payslip'" in code
    assert "assert response.status_code == 422" in code
    assert '@pytest.mark.req("REQ-013")' in code
    compile(code, "<case>", "exec")


def test_http_field_case_checks_json_value():
    code = render_case(_tc(expected=692.58, field="net", tolerance=0.005,
                           inputs={"method": "POST", "path": "/payslip", "json": {"hours": 40, "rate": 20}}))
    assert "response.json()['net']" in code and "pytest.approx(692.58" in code


@pytest.mark.parametrize("inputs", [{"method": "HACK", "path": "/payslip"}, {"method": "GET", "path": "payslip"}])
def test_http_invalid_request_rejected(inputs):
    with pytest.raises(ValueError):
        render_case(_tc(inputs=inputs))


def test_http_status_must_be_int():
    with pytest.raises(ValueError):
        render_case(_tc(expected="422"))
