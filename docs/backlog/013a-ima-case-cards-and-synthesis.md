# 013a-ima-case-cards-and-synthesis

- **状态**：Approved（`013` 竖切第 1 单：后端结构化案例/法条卡片提取 + `synthesis` 全景归纳流式生成，与 `012c`/`014a` 零文件重叠，允许 ZCode 立即施工）
- **提出日期**：2026-12-02
- **责任分工**：规约 / 考卷 / Review = Gemini ｜ 施工 / 单测 / `verify.py` = ZCode

## 1. 目标与背景
参考 ima 的多案例全景归纳效果：当用户描述案情或提问时，不仅召回原始切片，还能按文档去重聚合 `rag_documents` 中已抽取的 `case_detail` / `claims` / `outcomes` / `favor_party` 与法条信息，生成结构化卡片随 SSE `retrieval` 帧推送，并用全景归纳 Prompt 输出条理清晰的案例+法条清单。

## 2. 精确契约与修改指南（严守 `<= 200` 行，不动 `rag_service.py`）
- **新建 `backend/src/services/case_card_service.py`**（`<= 130` 行）：
  - `build_case_cards(repo: Any, sources: list[SourceChunk], limit: int = 12) -> list[CaseCard]`：
    - 按 `doc_id` 保留首次出现顺序去重（最多 `limit` 篇）；
    - 若 `repo` 有 `list_documents` 方法，读取文档元数据字典（按 `id` 索引；异常/无此方法时降级为空字典）；
    - 每篇文档生成 1 张 `CaseCard`：`card_type = "law"`（`is_law_doc(s.file_name, s.content)`）否则 `"case"`；从 `doc.case_detail.claim_items` 提取 `citations`、`key_facts`、`outcomes`（若无则回落 `doc.claims`/`doc.outcomes` 与切片摘要）。
  - `format_cards_for_prompt(cards: list[CaseCard]) -> str`：将每张卡片拼装为 `[卡片N] 《文件名》 | 立场 | 法条 | 事实 | 判项`。
- **修改 `backend/src/schemas/rag.py`**（实时行数见 `CODE_INDEX.md`，严守 `<= 200` 行）：
  - 新增 `CaseCard(BaseModel)`：`doc_id: UUID`, `file_name: str`, `card_type: str = "case"`, `favor_party: str = "unknown"`, `favor_reason: str = ""`, `citations: list[str] = Field(default_factory=list)`, `key_facts: list[str] = Field(default_factory=list)`, `outcomes: list[str] = Field(default_factory=list)`；
  - `AskRequest` 新增：`answer_style: str = Field(default="standard")`（`"standard"` | `"synthesis"`）；
  - `RetrieveResponse` 新增：`case_cards: list[CaseCard] = Field(default_factory=list)`。
- **修改 `backend/src/services/rag_stream_service.py`**（实时行数见 `CODE_INDEX.md`，`<= 200` 行）：
  - 在 `stream_ask()` 拿到 `res = await rag_service.retrieve(payload)` 后，若 `payload.answer_style == "synthesis"`，调用 `await build_case_cards(rag_service._repo, res.sources, limit=12)` 写入 `res.case_cards` 再推 `retrieval` 帧；
  - `_build_messages(res, question, answer_style="standard")`：当 `answer_style == "synthesis"` 时，使用全景归纳 System Prompt（要求按支持立场分组，逐条列出案名、核心行为/事实、适用法条与具体判赔金额）并将 `format_cards_for_prompt(res.case_cards)` 注入参考上下文。

## 3. 允许修改文件与红线
- **允许新增**：`backend/src/services/case_card_service.py`、`backend/tests/test_013a_case_cards_synthesis.py`
- **允许修改**：`backend/src/schemas/rag.py`、`backend/src/services/rag_stream_service.py`
- **严禁触碰**：禁止修改 `rag_service.py`（185/185）、`rag_search_repo.py`、`init_db.sql`、`frontend/`、`docs/PRD.md` 及历史测试。

## 4. 不可篡改考卷（`backend/tests/test_013a_case_cards_synthesis.py`，按 ACI 路标模板编写）
| 用例 | 场景 | 预期结果 |
| :--- | :--- | :--- |
| TC-01 | 卡片去重与字段提取 | 同一 `doc_id` 2 个切片 + 1 个法条切片传入 `build_case_cards`，输出去重为 2 张卡片，案例卡含 `favor_party`、`citations`、`key_facts`、`outcomes`，法条卡 `card_type == "law"` |
| TC-02 | `synthesis` 流式推送 | Mock `/ask/stream` 传 `answer_style="synthesis"`，`retrieval` 帧含非空 `case_cards`，且发给 LLM 的 Prompt 包含结构化卡片信息与全景归纳指令 |
| TC-03 | 行数红线扫描 | 静态检查 `case_card_service.py`、`schemas/rag.py`、`rag_stream_service.py` 均 `<= 200` 行 |
