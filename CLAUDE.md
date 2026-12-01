# Fullstack RAG 工程规范

- 单源码文件严格控制在 200 行以内，职责清晰分层（`api` / `schemas` / `services` / `repositories` / `infra`）。
- 数据库采用 `psycopg3` 异步连接池 (`AsyncConnectionPool`) + 原生 SQL + `pgvector`，不引入重型 ORM。
- 大文件上传必须走流式分块落盘 + 异步后台任务分批向量化，禁止在 HTTP 请求内同步阻塞解析或一次性读入内存。
- 本地统一通过根目录 `python3 run.py` 启动，生产通过 `python3 build.py` 打包。
