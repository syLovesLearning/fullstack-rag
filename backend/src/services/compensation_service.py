"""010 纯规则赔偿试算引擎：零 IO、零 LLM、零数据库，数字 100% 可预测可审计。"""

import re

from src.schemas.compensation import CompensationRequest, CompensationResult

_YEAR_RE = re.compile(r"(\d+(?:\.\d+)?)\s*年")
_MONTH_RE = re.compile(r"(\d+)\s*个?\s*月")
_SALARY_CLEAN_RE = re.compile(r"[,\s￥¥]")

_ILLEGAL = ("违法辞退", "违法解除", "开除", "无故辞退")
_NORMAL = ("协商解除", "裁员", "经济性裁员", "被动离职", "被迫离职", "拖欠工资", "未缴社保", "客观情况")
_NO_CONTRACT = ("未签劳动合同", "未签合同")


def parse_tenure_months(text: str) -> float:
    """工龄文本 → 月数：`3年`→36、`2年3个月`/`2年零3月`→27、`5个月`/`5月`→5、`1.5年`→18；无法解析→0。"""
    if not text or not text.strip():
        return 0.0
    t = text.strip().replace("零", "")
    year_match, month_match = _YEAR_RE.search(t), _MONTH_RE.search(t)
    months = float(month_match.group(1)) if month_match else 0.0
    if year_match:
        return float(year_match.group(1)) * 12.0 + months
    return months


def parse_salary_yuan(text: str) -> float:
    """月薪文本 → 元：`8000`/`8000元`→8000、`8k`→8000、`1.5万`→15000；无法解析→0。"""
    if not text or not text.strip():
        return 0.0
    t = _SALARY_CLEAN_RE.sub("", text.strip()).replace("元", "").replace("人民币", "")
    if not t:
        return 0.0
    scale = 1.0
    if t[-1] in ("k", "K"):
        scale, t = 1000.0, t[:-1]
    elif t[-1] in ("w", "W", "万"):
        scale, t = 10000.0, t[:-1]
    try:
        return float(t) * scale
    except ValueError:
        return 0.0


def calc_n_years(months: float) -> float:
    """法定年限折算：<6 个月计 0.5，>=6 个月计 1.0，整年取整；<=0 返回 0。"""
    if months <= 0:
        return 0.0
    y = int(months // 12)
    rem = months - y * 12
    if rem == 0:
        return float(y)
    if rem < 6:
        return y + 0.5
    return y + 1.0


def _resolve_reason(reason: str) -> tuple[float, list[str], float]:
    """返回 (multiplier, legal_basis, notice_pay)，代通知金由调用方按封顶后基数补算。"""
    if any(k in reason for k in _ILLEGAL):
        return 2.0, ["《劳动合同法》第87条", "《劳动合同法》第47条"], 0.0
    if any(k in reason for k in _NORMAL):
        basis = ["《劳动合同法》第46条", "《劳动合同法》第47条"]
        return 1.0, basis, -1.0  # -1 表示「待按 capped_salary 计算代通知金」
    if any(k in reason for k in _NO_CONTRACT):
        return 1.0, ["《劳动合同法》第82条"], 0.0
    return 1.0, ["《劳动合同法》第46条", "《劳动合同法》第47条"], 0.0


def estimate_compensation(req: CompensationRequest) -> CompensationResult:
    """按 010 契约逐条实现：优先显式月数/月薪，3 倍社平封顶，分类型倍率与代通知金。"""
    months = req.months_worked if req.months_worked is not None else parse_tenure_months(req.tenure_text)
    salary = req.monthly_salary if req.monthly_salary is not None else parse_salary_yuan(req.salary_text)
    n_years = calc_n_years(months)

    capped = bool(req.local_avg_salary and salary > 3 * req.local_avg_salary)
    if capped:
        capped_salary = round(3 * float(req.local_avg_salary), 2)
        capped_years = min(n_years, 12.0)
    else:
        capped_salary = salary
        capped_years = n_years

    notes: list[str] = []
    if not req.local_avg_salary:
        notes.append("未提供当地社平工资，未校验 3 倍封顶上限，建议补充以合规核算。")

    reason = (req.termination_reason or "").strip()
    multiplier, legal_basis, notice_marker = _resolve_reason(reason)

    if notice_marker < 0:  # 协商/裁员等合法补偿类：仅在 without_notice 时计 1 个月代通知金
        notice_pay = round(capped_salary, 2) if req.without_notice else 0.0
        if req.without_notice:
            legal_basis = [*legal_basis, "《劳动合同法》第40条"]
    else:
        notice_pay = 0.0

    if any(k in reason for k in _NO_CONTRACT):
        # 双倍工资差额：满 1 年最多 11 个月，按 (月数 - 1) 计，且不受 3 倍封顶 12 年上限约束
        capped_years = min(max(months - 1.0, 0.0), 11.0)
        notes.append("未签书面劳动合同：按第82条双倍工资差额计，最多 11 个月。")
    elif not any(k in reason for k in _ILLEGAL + _NORMAL + _NO_CONTRACT):
        notes.append("未识别具体解除类型，暂按 N 估算，建议补充解除方式。")

    total_amount = round(multiplier * capped_years * capped_salary + notice_pay, 2)
    tail = f" + {notice_pay}元" if notice_pay else ""
    formula = f"{multiplier} × {capped_years}年 × {capped_salary}元{tail} = {total_amount}元"

    return CompensationResult(
        parsed_months=float(months),
        parsed_salary=float(salary),
        n_years=float(n_years),
        multiplier=float(multiplier),
        notice_pay=float(notice_pay),
        capped=capped,
        capped_salary=float(capped_salary),
        capped_years=float(capped_years),
        total_amount=total_amount,
        formula=formula,
        legal_basis=legal_basis,
        notes=notes,
    )
