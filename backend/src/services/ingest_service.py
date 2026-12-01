"""基于 LlamaIndex 与 Markdown 标题结构的流式解析、切片与分批向量化入库服务。"""

import asyncio
from collections.abc import Iterator
import logging
from pathlib import Path
import re
from uuid import UUID

from docx import Document as DocxDocument
from llama_index.core import Document
from llama_index.core.embeddings import BaseEmbedding
from llama_index.core.node_parser import SentenceSplitter
from pypdf import PdfReader

from src.config import settings
from src.repositories.rag_repo import RagRepo

logger = logging.getLogger("fullstack_rag.ingest")
_FM_KV_RE = re.compile(r"^([a-zA-Z0-9_]+):\s*(.+)$")


def _parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    if not text.startswith("---\n"):
        return {}, text
    end = text.find("\n---\n", 4)
    if end == -1:
        return {}, text
    meta: dict[str, str] = {}
    for line in text[4:end].splitlines():
        if m := _FM_KV_RE.match(line.strip()):
            meta[m.group(1)] = m.group(2).strip().strip('"').strip("'")
    return meta, text[end + 5 :].strip()


def _split_md_sections(body: str) -> list[tuple[str, str]]:
    """按 ## / ### 标题切分 Markdown，保留所属章节路径。"""
    sections: list[tuple[str, str]] = []
    cur_h2, cur_h3 = "", ""
    buf: list[str] = []

    def _flush() -> None:
        txt = "\n".join(buf).strip()
        if txt:
            sec = f"{cur_h2} / {cur_h3}".strip(" /")
            sections.append((sec, txt))
        buf.clear()

    for ln in body.splitlines():
        if ln.startswith("## "):
            _flush()
            cur_h2, cur_h3 = ln[3:].strip(), ""
        elif ln.startswith("### "):
            _flush()
            cur_h3 = ln[4:].strip()
        else:
            buf.append(ln)
    _flush()
    return sections


class IngestService:
    def __init__(self, repo: RagRepo, embed_model: BaseEmbedding) -> None:
        self._repo = repo
        self._embed = embed_model
        self._splitter = SentenceSplitter(
            chunk_size=max(128, settings.chunk_size),
            chunk_overlap=min(settings.chunk_overlap, settings.chunk_size // 2),
        )

    def _iter_docx_blocks(self, file_path: Path) -> Iterator[str]:
        doc = DocxDocument(str(file_path))
        buf: list[str] = []
        buf_len = 0
        for p in doc.paragraphs:
            if txt := p.text.strip():
                buf.append(txt)
                buf_len += len(txt)
                if buf_len >= 16000:
                    yield "\n".join(buf)
                    buf, buf_len = [], 0
        for table in doc.tables:
            for row in table.rows:
                cells = [c.text.strip().replace("\n", " ") for c in row.cells if c.text.strip()]
                if cells:
                    line = " | ".join(cells)
                    buf.append(line)
                    buf_len += len(line)
            if buf_len >= 16000:
                yield "\n".join(buf)
                buf, buf_len = [], 0
        if buf:
            yield "\n".join(buf)

    def _parse_markdown_chunks(self, file_path: Path) -> list[str]:
        """针对清洗后的 Frontmatter Markdown：按章节切分并注入 [案号/标题 | 章节] 前缀。"""
        raw = file_path.read_text(encoding="utf-8", errors="ignore")
        meta, body = _parse_frontmatter(raw)
        is_law_md = bool(meta.get("law_title") or meta.get("law_id"))
        doc_label = meta.get("case_number") or meta.get("law_title") or meta.get("title") or file_path.stem
        prefix_type = "案例" if meta.get("doc_type") == "case" else ("法条" if is_law_md else "文档")

        chunks: list[str] = []
        for sec_title, sec_body in _split_md_sections(body):
            if is_law_md and not sec_title:
                continue  # 跳过法律全文顶部的元信息导语，保留逐条 ## 第X条
            ctx_head = f"[{prefix_type}: {doc_label}" + (f" | {sec_title}]" if sec_title else "]")
            if len(sec_body) <= settings.chunk_size:
                chunks.append(f"{ctx_head}\n{sec_body}")
                continue
            nodes = self._splitter.get_nodes_from_documents([Document(text=sec_body)])
            for node in nodes:
                if txt := node.get_content().strip():
                    chunks.append(f"{ctx_head}\n{txt}")
        return chunks

    def _iter_documents(self, file_path: Path) -> Iterator[Document]:
        suffix = file_path.suffix.lower()
        if suffix == ".pdf":
            reader = PdfReader(str(file_path))
            for idx, page in enumerate(reader.pages, start=1):
                if text := (page.extract_text() or "").strip():
                    yield Document(text=text, metadata={"page": idx, "file_name": file_path.name})
        elif suffix == ".docx":
            for idx, block in enumerate(self._iter_docx_blocks(file_path), start=1):
                if block.strip():
                    yield Document(text=block, metadata={"section": idx, "file_name": file_path.name})
        elif suffix == ".doc":
            raise ValueError("暂不支持旧版二进制 .doc 格式，请先另存为 .docx 或 .pdf 后上传")
        else:
            with file_path.open("r", encoding="utf-8", errors="ignore") as f:
                part = 0
                while block := f.read(65536):
                    if block.strip():
                        part += 1
                        yield Document(text=block, metadata={"part": part, "file_name": file_path.name})

    def _parse_to_chunks(self, file_path: Path) -> list[str]:
        if file_path.suffix.lower() == ".md":
            return self._parse_markdown_chunks(file_path)
        chunks: list[str] = []
        for doc in self._iter_documents(file_path):
            for node in self._splitter.get_nodes_from_documents([doc]):
                if text := node.get_content().strip():
                    chunks.append(text)
        return chunks

    async def process_file(self, doc_id: UUID, file_path: Path, cleanup: bool = True) -> None:
        """后台异步执行：结构化切片 -> 清旧切片 -> 分批向量化写 pgvector -> 更新进度。"""
        await self._repo.update_status(doc_id, "PROCESSING", total_chunks=0, processed_chunks=0)
        try:
            chunks = await asyncio.to_thread(self._parse_to_chunks, file_path)
            if not chunks:
                raise ValueError("未能从文件中提取到有效文本内容")

            total = len(chunks)
            await self._repo.clear_chunks(doc_id)
            await self._repo.update_status(doc_id, "PROCESSING", total_chunks=total, processed_chunks=0)

            batch_size = max(1, settings.embed_batch_size)
            processed = 0
            for start in range(0, total, batch_size):
                batch_texts = chunks[start : start + batch_size]
                vectors = await self._embed.aget_text_embedding_batch(batch_texts)
                rows = [(start + i, txt, vec) for i, (txt, vec) in enumerate(zip(batch_texts, vectors))]
                await self._repo.insert_chunks_batch(doc_id, rows)
                processed += len(rows)
                await self._repo.update_status(doc_id, "PROCESSING", total_chunks=total, processed_chunks=processed)

            await self._repo.update_status(doc_id, "READY", total_chunks=total, processed_chunks=total)
            logger.info("文档入库完成: doc_id=%s, chunks=%s", doc_id, total)
        except Exception as exc:
            logger.exception("文档入库失败: doc_id=%s", doc_id)
            await self._repo.update_status(doc_id, "FAILED", error_msg=str(exc)[:500])
        finally:
            if cleanup:
                file_path.unlink(missing_ok=True)
