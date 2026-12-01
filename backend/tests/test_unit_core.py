"""纯函数单元测试：MCP 解析、引用提取、向量编码、中英文分词（不依赖数据库）。"""
import math
from uuid import uuid4

from src.infra.embeddings import _hash_text_to_vec
from src.infra.pkulaw_mcp import PkulawMcpClient, _build_item_content, _parse_mcp_payload, parse_mcp_items
from src.infra.tokenizer import tokenize_for_bm25
from src.schemas.rag import SourceChunk
from src.services.rag_service import _chunk_reference, _format_citations


class _FakeResp:
    def __init__(self, text: str, ctype: str) -> None:
        self.text = text
        self.headers = {"content-type": ctype}


def _chunk(content: str, file_name: str = "x.md", idx: int = 0) -> SourceChunk:
    return SourceChunk(
        chunk_id=uuid4(), doc_id=uuid4(), file_name=file_name, chunk_index=idx,
        score=0.5, content=content,
    )


# ---------- 分词 ----------

def test_tokenizer_cjk_bigrams_and_ascii() -> None:
    toks = tokenize_for_bm25("第47条 经济补偿 N+1").split()
    assert "47" in toks
    assert "n" in toks and "1" in toks  # ASCII 按 + 分割为两个词元
    assert "经" in toks and "济" in toks  # 单字
    assert "经济" in toks and "补偿" in toks  # 双字


def test_tokenizer_ascii_only() -> None:
    toks = tokenize_for_bm25("Hello, World-2024").split()
    assert "hello" in toks
    assert "world-2024" in toks


# ---------- 向量 ----------

def test_hash_vec_dim_and_normalized() -> None:
    v = _hash_text_to_vec("经济补偿", 1024)
    assert len(v) == 1024
    norm = math.sqrt(sum(x * x for x in v))
    assert abs(norm - 1.0) < 1e-6


def test_hash_vec_deterministic() -> None:
    assert _hash_text_to_vec("同一段文本", 64) == _hash_text_to_vec("同一段文本", 64)


def test_hash_vec_keyword_overlap_stronger() -> None:
    a = _hash_text_to_vec("劳动合同法 经济补偿 裁员", 256)
    b = _hash_text_to_vec("经济补偿", 256)
    c = _hash_text_to_vec("食品安全卫生", 256)
    sim_ab = sum(x * y for x, y in zip(a, b))
    sim_ac = sum(x * y for x, y in zip(a, c))
    assert sim_ab > sim_ac


# ---------- MCP 报文解析 ----------

def test_parse_mcp_payload_json() -> None:
    r = _FakeResp('{"jsonrpc":"2.0","result":{"a":1}}', "application/json")
    assert _parse_mcp_payload(r) == {"jsonrpc": "2.0", "result": {"a": 1}}


def test_parse_mcp_payload_sse_takes_last_event() -> None:
    r = _FakeResp('data: {"a":1}\n\ndata: {"a":2}\n\n', "text/event-stream")
    assert _parse_mcp_payload(r) == {"a": 2}


# ---------- 案例/法条正文拼装 ----------

def test_build_content_law_article() -> None:
    assert _build_item_content({"article_content": "第四十七条 经济补偿…"}) == "第四十七条 经济补偿…"


def test_build_content_case_structured() -> None:
    out = _build_item_content({
        "identified": "本院认为：应维持原判。",
        "judgment_result": "驳回上诉，维持原判。",
        "referee_basis": "《劳动合同法》第四十一条",
    })
    assert "本院认为" in out
    assert "裁判结果" in out and "维持原判" in out
    assert "法律依据" in out and "第四十一条" in out


def test_build_content_case_minimal_not_raw_json() -> None:
    out = _build_item_content({
        "title": "某劳动争议判决书", "case_number": "(2021)鄂01民终792号",
        "court": "某法院", "party": "张三;某公司",
    })
    assert "某劳动争议判决书" in out
    assert "(2021)鄂01民终792号" in out
    assert '"title"' not in out  # 不再是 raw json


def test_build_content_empty_falls_back_json() -> None:
    assert "gid" in _build_item_content({"gid": "abc"})


# ---------- MCP items 解析 ----------

def test_parse_items_from_content_blocks() -> None:
    result = {"content": [{"text": '{"title":"某案","case_number":"(2021)xxx","article_content":"正文内容"}'}]}
    items = parse_mcp_items(result, limit=5)
    assert len(items) == 1
    assert items[0]["title"].startswith("某案")
    assert items[0]["content"] == "正文内容"


def test_parse_items_from_structured_content() -> None:
    result = {"structuredContent": {"data": [{"law_title": "劳动合同法", "article_content": "条文"}]}}
    items = parse_mcp_items(result, limit=5)
    assert len(items) == 1
    assert items[0]["title"].startswith("劳动合同法")


# ---------- Token 归一化（Bearer Bearer 回归） ----------

def test_headers_normalize_bearer_prefix() -> None:
    client = PkulawMcpClient(None)  # type: ignore[arg-type]
    h = client._headers("Bearer d0145b0c-xxx")
    assert h["Authorization"] == "Bearer d0145b0c-xxx"


def test_headers_plain_token() -> None:
    client = PkulawMcpClient(None)  # type: ignore[arg-type]
    assert PkulawMcpClient(None)._headers("plain-token")["Authorization"] == "Bearer plain-token"  # type: ignore[arg-type]
    assert client._headers("tok", "sid-1")["Mcp-Session-Id"] == "sid-1"


# ---------- 引用标签 ----------

def test_chunk_reference_extracts_law_article_url() -> None:
    label, url = _chunk_reference(_chunk("…中华人民共和国劳动合同法(2012修正) 第四十七条 来源：https://www.pkulaw.com/chl/7ab5f.html?way=mcp 经济补偿…"))
    assert "劳动合同法" in label
    assert "第四十七条" in label
    assert "https://www.pkulaw.com" in url


def test_chunk_reference_falls_back_to_filename() -> None:
    label, url = _chunk_reference(_chunk("本院认为：……", file_name="案例_经济性裁员.md"))
    assert label == "案例_经济性裁员.md"
    assert url == ""


def test_format_citations_structure() -> None:
    out = _format_citations([_chunk("中华人民共和国劳动合同法 第四十七条 经济补偿 https://www.pkulaw.com/chl/x.html")], limit=1)
    assert "[1]" in out
    assert "第四十七条" in out
    assert "出处：" in out
    assert "链接：" in out
    assert "原文：" in out