# ADR-001：原生 psycopg3 SQL + 四路融合检索 + 轻量化工具边界

- **状态**：Accepted（已锁定）
- **日期**：2026-12-01

## 1. 定论
1. 数据访问层坚持 `psycopg3` 异步连接池 + 显式原生 SQL + `pgvector`，不引入 ORM。
2. 检索链路锁定为「向量 + `tsvector` BM25 + 实体法条通道 + 法条→案例关联（`law_linker.py`）」四路 RRF 融合，并屏蔽民诉法等程序法对实体劳动法条锚点的干扰。
3. 源码单文件严格 `< 200` 行；`llama-index` 仅限于 `ingest_service.py` 与 `rag_service.py` 中的切片/Embedding 接口抽象，不引入完整 Agent 黑盒调度器。

## 2. 原因与权衡
- 劳动法问答强依赖“精确法条号 + 对应裁判案例”的联动，通用 ORM 与纯向量黑盒难以精细控制 SQL 过滤条件与 `tsvector` 权重。
- 单文件 `< 200` 行与原生 SQL 能最大化降低 ZCode / Codex 等编程智能体的阅读与修改失误率。

## 3. 淘汰的备选方案
- **SQLAlchemy ORM**：增加异步会话生命周期与迁移复杂度，不利于 `pgvector` 与自定义 SQL 调优。
- **全套 LangChain / LlamaIndex Agent 框架**：黑盒调度难以排查 Trace 耗时与中文法律锚点规则。

## 4. 失效 / 重评条件
- 当数据库需要同时兼容多款异构关系型数据库（非 PostgreSQL）时，重评原生 SQL 方案。
- 当单库案例突破百万级且单机 `pgvector` HNSW 查询 P95 > 500ms 时，重评独立向量检索引擎拆分。
