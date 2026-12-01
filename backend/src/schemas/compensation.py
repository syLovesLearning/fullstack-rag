"""010 确定性赔偿试算 Schema（纯规则，不依赖 LLM / 数据库）。"""

from pydantic import BaseModel, Field


class CompensationRequest(BaseModel):
    tenure_text: str = ""
    salary_text: str = ""
    termination_reason: str = ""
    months_worked: float | None = Field(default=None, ge=0, le=600)
    monthly_salary: float | None = Field(default=None, ge=0, le=1000000)
    without_notice: bool = False
    local_avg_salary: float | None = Field(default=None, gt=0)


class CompensationResult(BaseModel):
    parsed_months: float
    parsed_salary: float
    n_years: float
    multiplier: float
    notice_pay: float
    capped: bool
    capped_salary: float
    capped_years: float
    total_amount: float
    formula: str
    legal_basis: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
