# ADR-002：Windows 单节点数据中枢 + 阿里云反向代理

- **状态**：Accepted（已锁定）
- **日期**：2026-12-01

## 1. 定论
1. **唯一数据与算力中心**：全量法律语料（`data/`）、PostgreSQL 基准库（`rag_db`）与本地 Embedding 服务（Windows RTX 2070 Ollama `Qwen3-Embedding-4B`，1024 维 MRL 截断）统一收口在 Windows 主机。
2. **Mac 研发接入**：Mac 本地开发时通过 WireGuard 内网连接 Windows Postgres 与 Ollama，不单独维护第二份离线数据库快照。
3. **公网访问架构**：外部演示通过阿里云 Nginx 经 WireGuard 反向代理到 Windows 服务，不把法律语料与向量库搬迁到云端。
4. **安全隔离**：`.gitignore` 与 `pack_zip.py` 永久排除 `data/` 目录，禁止将第三方法律文书推入公开 GitHub 仓库或代码审稿压缩包。

## 2. 原因与权衡
- 彻底消除 Mac / Windows / 云端三地数据库同步与不同 Embedding 模型导致的向量空间错位问题。
- 充分利用本地 RTX 2070 算力，避免云端 GPU 高额成本与公网数据泄露风险。

## 3. 淘汰的备选方案
- **阿里云独立部署数据库 + 云端 API Embedding**：需要三端定期 `pg_dump` 同步且不能复用本地免费 Ollama 向量。

## 4. 失效 / 重评条件
- 当 Windows 家用宽带稳定性无法满足 7×24 对外服务 SLA，或语料需要全公网高并发访问时，重评迁回云端独立数据库与在线 Embedding API。
