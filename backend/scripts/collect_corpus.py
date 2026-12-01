"""裁员主题语料采集器：批量从北大法宝 MCP 抓取法条/法规/案例并入库本地 RAG。

用法：
    python backend/scripts/collect_corpus.py

说明：
- 复用项目自身的 PkulawMcpClient 抓取、RagRepo 去重、IngestService 切分与向量化；
- 幂等：按文件 SHA-256 去重，重复运行自动跳过已入库内容；
- Windows 上自动切换到 SelectorEventLoop（psycopg 异步需要）。
"""

import asyncio
import hashlib
import re
import sys
from pathlib import Path

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from src.config import settings
from src.infra.embeddings import create_embedding_model
from src.infra.http_client import create_http_client
from src.infra.pkulaw_mcp import PkulawMcpClient
from src.infra.postgres import create_pg_pool
from src.repositories.rag_repo import RagRepo
from src.services.ingest_service import IngestService

LAW_URL = "https://apim-gateway.pkulaw.com/mcp-law-search-service"
CASE_URL = "https://apim-gateway.pkulaw.com/mcp-case"

# (tool_name, endpoint_url, query, top_k)
QUERIES: list[tuple[str, str, str, int]] = [
    # —— 法条原文：《劳动合同法》核心条款 ——
    ("search_law_articles", LAW_URL, "经济性裁员 裁减人员 二十人以上 百分之十 用人单位", 10),
    ("search_law_articles", LAW_URL, "用人单位 提前三十日 书面通知 解除劳动合同 代通知金", 10),
    ("search_law_articles", LAW_URL, "劳动者患病 非因工负伤 医疗期满 不能从事原工作 解除劳动合同", 10),
    ("search_law_articles", LAW_URL, "客观情况发生重大变化 劳动合同无法履行 协商变更", 10),
    ("search_law_articles", LAW_URL, "裁减人员 优先留用 订立较长期限 无固定期限劳动合同", 10),
    ("search_law_articles", LAW_URL, "经济补偿 每满一年支付一个月工资 六个月以上不满一年", 10),
    ("search_law_articles", LAW_URL, "月工资高于平均工资三倍 经济补偿 十二年 封顶", 10),
    ("search_law_articles", LAW_URL, "违法解除劳动合同 赔偿金 经济补偿标准二倍 第四十七条", 10),
    ("search_law_articles", LAW_URL, "不得解除劳动合同 孕期 产期 哺乳期 职业病", 10),
    ("search_law_articles", LAW_URL, "试用期 不符合录用条件 解除劳动合同 说明理由", 10),
    ("search_law_articles", LAW_URL, "不能胜任工作 培训 调整工作岗位 仍不能胜任 解除", 10),
    ("search_law_articles", LAW_URL, "无固定期限劳动合同 连续订立二次固定期限 续订", 10),
    # —— 法规标题检索 ——
    ("search_laws", LAW_URL, "中华人民共和国劳动合同法", 5),
    ("search_laws", LAW_URL, "中华人民共和国劳动合同法实施条例", 5),
    # —— 典型案例检索 ——
    ("search_cases_by_keyword", CASE_URL, "经济性裁员", 10),
    ("search_cases_by_keyword", CASE_URL, "违法解除劳动合同 赔偿金 二倍 经济补偿", 10),
    ("search_cases_by_keyword", CASE_URL, "客观情况发生重大变化 解除 经济补偿", 10),
    ("search_cases_by_keyword", CASE_URL, "裁员 未提前三十日通知 代通知金", 10),
    ("search_cases_by_keyword", CASE_URL, "试用期 不符合录用条件 解除", 10),
    ("search_cases_by_keyword", CASE_URL, "孕期 解除劳动合同 恢复劳动关系", 10),
    ("search_cases_by_keyword", CASE_URL, "不能胜任工作 培训 调岗 解除 违法", 10),
    ("search_cases_by_keyword", CASE_URL, "高管 解除劳动合同 经济补偿 劳动争议", 10),
    # —— 司法解释与更多高值样本 ——
    ("search_laws", LAW_URL, "最高人民法院关于审理劳动争议案件适用法律问题的解释", 5),
    ("search_law_articles", LAW_URL, "经济补偿 赔偿金 计算基数 司法解释 前十二个月", 10),
    ("search_law_articles", LAW_URL, "未签订书面劳动合同 二倍工资 劳动关系解除", 10),
    ("search_cases_by_keyword", CASE_URL, "经济性裁员 违法 恢复劳动关系 继续履行", 10),
    ("search_cases_by_keyword", CASE_URL, "经济补偿金 计算基数 前十二个月平均工资", 10),
]


def _slug(text: str) -> str:
    text = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]+", "_", text.strip())
    return text[:30] or "query"


def _build_markdown(label: str, query: str, tool_name: str, items: list) -> str:
    lines: list[str] = []
    for it in items:
        lines.append(
            f"## [{it['rank']}] {it['title']}\n"
            f"- 属性：{it.get('meta', '')}\n"
            f"- 来源：{it.get('citation', '')}\n\n"
            f"{it['content']}"
        )
    head = f"# 北大法宝 {label}采集：{query}\n\n（工具：{tool_name}）\n"
    return head + "\n\n---\n\n".join(lines) + "\n"


async def main() -> None:
    pool = await create_pg_pool(settings.pg_dsn)
    http_client = create_http_client()
    repo = RagRepo(pool)
    embed = create_embedding_model(http_client)
    ingest = IngestService(repo, embed)
    mcp = PkulawMcpClient(http_client)
    upload_dir = Path(settings.upload_dir)
    upload_dir.mkdir(parents=True, exist_ok=True)

    created = 0
    skipped = 0
    try:
        for tool, url, query, top_k in QUERIES:
            label = "法规" if tool == "search_laws" else ("法条" if url == LAW_URL else "案例")
            res = await mcp.fetch_data(query=query, top_k=top_k, endpoint_url=url, tool_name=tool)
            items = res.get("items") or []
            if not items:
                print(f"[skip] 0条 | {label} | {query} | err={res.get('error', '')[:120]}", flush=True)
                continue
            md = _build_markdown(label, query, tool, items)
            md_bytes = md.encode("utf-8")
            digest = hashlib.sha256(md_bytes).hexdigest()
            existing = await repo.get_by_hash(digest)
            if existing:
                skipped += 1
                print(f"[dup] 已存在 | {label} | {query}", flush=True)
                continue
            safe = f"{label}_{_slug(query)}"
            doc = await repo.create_document(safe + ".md", digest, len(md_bytes), None)
            file_path = upload_dir / f"{doc['id']}_{safe}.md"
            file_path.write_bytes(md_bytes)
            await ingest.process_file(doc["id"], file_path)
            created += 1
            print(f"[ok] +{len(items)}条 | {label} | {query} -> {safe}", flush=True)
    finally:
        await http_client.aclose()
        await pool.close()

    print(f"\nDONE: 新增 {created} 篇，去重跳过 {skipped} 篇", flush=True)


if __name__ == "__main__":
    asyncio.run(main())