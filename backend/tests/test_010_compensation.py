"""010 确定性劳动法赔偿试算器 — 不可篡改考卷（TC-01 ~ TC-06）。

契约来源：docs/backlog/010-labor-compensation-calculator.md 第 4 节。
"""

import subprocess
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient

from src.api.deps import create_access_token
from src.main import app
from src.schemas.auth import AuthContext
from src.schemas.compensation import CompensationRequest
from src.services.compensation_service import calc_n_years, estimate_compensation, parse_tenure_months

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"


# ------------------------------ TC-01 ------------------------------

def test_tc01_tenure_boundary_calculation() -> None:
    cases = [
        ("5个月", 0.5),
        ("6个月", 1.0),
        ("2年3个月", 2.5),
        ("2年6个月", 3.0),
    ]
    for raw, expected_n in cases:
        months = parse_tenure_months(raw)
        assert calc_n_years(months) == expected_n


# ------------------------------ TC-02 ------------------------------

def test_tc02_salary_unit_and_2n_illegal_dismissal() -> None:
    res = estimate_compensation(CompensationRequest(
        tenure_text="3年", salary_text="1.2万", termination_reason="违法辞退",
    ))
    assert res.parsed_salary == 12000.0
    assert res.multiplier == 2.0
    assert res.total_amount == 72000.0
    assert any("第87条" in b for b in res.legal_basis)


# ------------------------------ TC-03 ------------------------------

def test_tc03_n_plus_1_and_3x_avg_salary_cap() -> None:
    res = estimate_compensation(CompensationRequest(
        months_worked=180, salary_text="30k", termination_reason="裁员",
        without_notice=True, local_avg_salary=8000,
    ))
    assert res.capped is True
    assert res.capped_salary == 24000.0
    assert res.capped_years == 12.0
    assert res.notice_pay == 24000.0
    assert res.total_amount == 312000.0
    assert any("第40条" in b for b in res.legal_basis)


# ------------------------------ TC-04 ------------------------------

def test_tc04_unwritten_contract_double_wage_diff() -> None:
    res = estimate_compensation(CompensationRequest(
        months_worked=6, monthly_salary=5000, termination_reason="未签劳动合同",
    ))
    assert res.total_amount == 25000.0
    assert any("第82条" in b for b in res.legal_basis)


# ------------------------------ TC-05 ------------------------------

def test_tc05_http_route_and_jwt_auth() -> None:
    token = create_access_token(AuthContext(user_id=uuid4(), username="tester", role="user", groups=["public"]))
    with TestClient(app) as client:
        unauth = client.post("/api/v1/rag/compensation/estimate", json={"tenure_text": "3年", "salary_text": "8000"})
        assert unauth.status_code == 401

        ok = client.post(
            "/api/v1/rag/compensation/estimate",
            headers={"Authorization": f"Bearer {token}"},
            json={"tenure_text": "3年", "salary_text": "8000", "termination_reason": "违法辞退"},
        )
        assert ok.status_code == 200
        body = ok.json()
        assert body["total_amount"] == 48000.0
        assert body["multiplier"] == 2.0


# ------------------------------ TC-06 ------------------------------

def test_tc06_frontend_build_and_200_line_guard_010() -> None:
    build = subprocess.run(
        "pnpm type-check && pnpm build", cwd=FRONTEND, capture_output=True, text=True, encoding="utf-8", timeout=300, shell=True
    )
    assert build.returncode == 0, f"前端构建/类型检查失败:\n{build.stdout}\n{build.stderr}"
    for base, globs in ((FRONTEND / "src", ("*.vue", "*.ts")), (BACKEND / "src", ("*.py",))):
        for g in globs:
            for p in base.rglob(g):
                n = len(p.read_text(encoding="utf-8").splitlines())
                assert n <= 200, f"{p.relative_to(ROOT)} 超 200 行: {n}"
