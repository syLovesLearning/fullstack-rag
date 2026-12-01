# Fullstack RAG Starter

基于 `FastAPI + PostgreSQL (pgvector) + Vue 3 (Vite)` 的精简基础 RAG 工程，支持大文件流式落盘、后台异步分批向量化入库与溯源问答。

## 快速启动

1. 确保本地已启动 PostgreSQL 且安装了 `pgvector` 扩展。
2. 首次运行会自动复制 `backend/.env.example` 为 `backend/.env`，请填入你的 `PG_DSN` 和 `LLM_API_KEY`（默认兼容智谱 `embedding-3` + `glm-4-flash`）。
3. 一键启动前后端：

```bash
python3 run.py
```

- 后端地址：`http://127.0.0.1:8003`（文档：`http://127.0.0.1:8003/docs`）
- 前端地址：`http://localhost:5177/rag/`

## 核心特性

- **大文件防 OOM 上传**：前端 `FormData` 上传，后端 1MB 分块流式写盘并实时计算 SHA-256 去重。
- **异步批处理入库**：`BackgroundTasks` 后台按页/按块流式解析（支持 PDF、TXT、MD、CSV、JSON、代码文件），分批调用 Embedding（带 429/503 指数退避重试）并逐批写入 PostgreSQL，前端实时轮询进度。
- **引用溯源问答**：基于 `pgvector` 余弦距离检索 Top-K 切片，支持按指定文档范围过滤并展示原文片段与相似度分数。
