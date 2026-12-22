"""旅行知识库：文档切分 → 多路召回（向量 + 关键词 + 知识图谱）→ 去重融合 → Rerank 精排。

设计目标：
1. 三路召回互补：语义向量、中文 bigram TF-IDF 关键词、文档结构化知识图谱；
2. 所有通道都有降级：无 chromadb / 无 embedding 时跳过向量路，无 rerank 时保留融合排序；
3. 知识文档即数据：新增一个城市 md 文件，就自动具备该城市的规划与图谱召回能力。
"""

from __future__ import annotations

import math
import re
import tempfile
from collections import Counter, defaultdict
from contextlib import suppress
from pathlib import Path

from app.config import KNOWLEDGE_DIR, VECTORDB_DIR, settings
from app.models import Attraction, RagHit
from app.rag.embeddings import build_embedding_function, build_reranker
from app.rag.parsers import ParseError, parse_file

try:
    import chromadb
except ImportError:  # 可选依赖
    chromadb = None

CITY_NAMES = [
    "成都", "杭州", "西安", "苏州", "北京", "上海", "厦门", "重庆", "南京",
    "武汉", "广州", "深圳", "长沙", "青岛", "昆明", "大理", "丽江", "洛阳",
    "天津", "黄山", "桂林", "三亚",
    # 扩展热门目的地
    "哈尔滨", "张家界", "九寨沟", "敦煌", "拉萨", "贵阳", "扬州", "泉州",
]

CATEGORY_HINTS = [
    ("网红", ["网红", "打卡", "夜游", "拍照"]),
    ("亲子", ["亲子", "熊猫", "儿童", "乐园"]),
    ("徒步", ["徒步", "登山", "爬山"]),
    ("自然", ["自然", "湿地", "湖", "山", "海滨"]),
    ("美食", ["美食", "小吃", "街区"]),
    ("人文", ["人文", "历史", "园林", "古迹", "博物馆", "寺庙"]),
]

# 图谱召回：章节主题词（用于把查询意图映射到对应文档章节）
SECTION_MATCH_TERMS = {
    "核心景点": ("景点", "打卡"),
    "美食": ("美食", "吃", "小吃"),
    "住宿": ("住宿", "酒店"),
    "避坑": ("避坑", "注意"),
    "路线": ("路线", "行程"),
    "交通": ("交通", "高铁", "飞机", "自驾"),
    "预算": ("预算",),
    "节奏": ("节奏", "轻松", "适中", "密集"),
    "季节": ("季节", "天气", "春", "夏", "秋", "冬"),
    "特点": ("特点", "介绍"),
    "攻略": ("攻略",),
}

FOOD_NOISE = (
    "适合", "建议", "推荐", "集中", "偏贵", "性价比", "本地", "景区", "正餐",
    "更高", "可以", "避免", "选择", "体验", "小吃", "附近", "商圈", "住宿", "注意",
)

# 多路融合参数：RRF 倒数排名融合，避免三个通道分数量纲不一致
RRF_K = 60
ROUTE_WEIGHTS = {"vector": 1.0, "keyword": 1.0, "kg": 0.8}


def tokenize(text: str) -> list[str]:
    """中文按 bigram 切分，英文数字按词切分，无需分词依赖。"""
    tokens: list[str] = []
    for run in re.findall(r"[\u4e00-\u9fff]+", text):
        if len(run) == 1:
            tokens.append(run)
        else:
            tokens.extend(run[i : i + 2] for i in range(len(run) - 1))
    tokens.extend(w.lower() for w in re.findall(r"[a-zA-Z0-9]+", text))
    return tokens


def _chunk_document(text: str, source: str) -> list[dict]:
    """按段落标题与条目切块，单块约 400 字。"""
    chunks: list[dict] = []
    current_title = ""
    buffer: list[str] = []

    def flush() -> None:
        content = "\n".join(buffer).strip()
        if content:
            chunks.append(
                {
                    "id": f"{source}-{len(chunks)}",
                    "source": source,
                    "category": current_title,
                    "content": content,
                    "city": next((c for c in CITY_NAMES if c in source), ""),
                }
            )
        buffer.clear()

    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("# "):
            continue
        if line.startswith("## "):
            flush()
            current_title = line[3:].strip()
            continue
        buffer.append(line)
        if sum(len(x) for x in buffer) >= 400:
            flush()
    flush()
    return chunks


def _extract_food_terms(text: str) -> list[str]:
    """从「美食推荐」章节抽取菜品/餐饮名词，作为知识图谱中的美食实体。"""
    terms: list[str] = []
    for sentence in re.split(r"[。；;\n]", text):
        for raw in re.split(r"[、，,（()）]", sentence):
            term = raw.strip()
            if not (2 <= len(term) <= 6):
                continue
            if re.search(r"[：:0-9A-Za-z]", term) or any(w in term for w in FOOD_NOISE):
                continue
            if term not in terms:
                terms.append(term)
    return terms


class _HashEmbedding:
    """离线可用的确定性字符向量，避免首次运行下载 embedding 模型。"""

    def __call__(self, input: list[str]) -> list[list[float]]:
        dim = 128
        vectors: list[list[float]] = []
        for text in input:
            vec = [0.0] * dim
            for token in tokenize(text):
                h = 0
                for ch in token:
                    h = (h * 31 + ord(ch)) & 0xFFFFFFFF
                vec[h % dim] += 1.0
            norm = math.sqrt(sum(v * v for v in vec)) or 1.0
            vectors.append([v / norm for v in vec])
        return vectors

    def embed_query(self, input: list[str]) -> list[list[float]]:
        """Chroma 1.5+ 查询链路调用 embed_query，离线降级同样支持。"""
        return self(input)

    def name(self) -> str:
        return "offline_hash_embedding"


class KnowledgeBase:
    """旅行知识库单例。"""

    def __init__(self) -> None:
        self.chunks: list[dict] = []
        self.docs: dict[str, str] = {}
        self.idf: dict[str, float] = {}
        self._collection = None
        self._embedding_name = "offline_hash"
        self._chunks_by_id: dict[str, dict] = {}
        self._chunk_tf: dict[str, Counter[str]] = {}
        self._graph_nodes: dict[str, dict] = {}
        self._graph_edges: dict[str, dict[str, float]] = {}
        self._node_chunks: dict[str, dict[str, float]] = {}
        self._load_documents()
        self._build_index()
        self._init_chroma()
        self._reranker = build_reranker()  # Key 有效时启用精排，否则为 None 自动跳过

    # ---------- 数据加载 ----------
    def _load_documents(self) -> None:
        KNOWLEDGE_DIR.mkdir(parents=True, exist_ok=True)
        for pattern in ("*.md", "*.txt"):
            for path in sorted(KNOWLEDGE_DIR.glob(pattern)):
                text = path.read_text(encoding="utf-8")
                self.docs[path.stem] = text
                self.chunks.extend(_chunk_document(text, path.stem))

    def _add_chunks_to_collection(self, chunks: list[dict], batch: int) -> None:
        """把片段分批写入向量集合（调用方负责上下文与容错）。"""
        for start in range(0, len(chunks), batch):
            group = chunks[start : start + batch]
            self._collection.add(
                ids=[c["id"] for c in group],
                documents=[c["content"] for c in group],
                metadatas=[
                    {"source": c["source"], "category": c["category"], "city": c["city"]}
                    for c in group
                ],
            )

    def _build_index(self) -> None:
        self._chunks_by_id = {chunk["id"]: chunk for chunk in self.chunks}
        df: Counter[str] = Counter()
        self._chunk_tf = {}
        for chunk in self.chunks:
            tf = Counter(tokenize(chunk["content"]))
            self._chunk_tf[chunk["id"]] = tf
            df.update(tf.keys())
        total = max(len(self.chunks), 1)
        self.idf = {tok: math.log((total + 1) / (n + 1)) + 1 for tok, n in df.items()}
        self._build_graph()

    # ---------- 知识图谱（城市/景点/美食/类别/章节 → 片段） ----------
    def _build_graph(self) -> None:
        """从结构化攻略构建轻量知识图谱，作为第三路召回通道。

        实体：城市、景点、美食、景点类别、文档章节；边：包含/属于/提及。
        每个实体关联到佐证片段，检索时由查询实体沿边扩展召回片段。
        """
        self._graph_nodes = {}
        self._graph_edges = {}
        self._node_chunks = {}

        def add_node(node_id: str, ntype: str, name: str, city: str = "") -> None:
            self._graph_nodes.setdefault(node_id, {"type": ntype, "name": name, "city": city})
            self._graph_edges.setdefault(node_id, {})
            self._node_chunks.setdefault(node_id, {})

        def link(a: str, b: str, weight: float) -> None:
            self._graph_edges[a][b] = max(self._graph_edges[a].get(b, 0.0), weight)
            self._graph_edges[b][a] = max(self._graph_edges[b].get(a, 0.0), weight)

        def attach(node_id: str, chunk_id: str, weight: float = 1.0) -> None:
            bucket = self._node_chunks[node_id]
            bucket[chunk_id] = max(bucket.get(chunk_id, 0.0), weight)

        chunks_by_city: dict[str, list[dict]] = defaultdict(list)
        for chunk in self.chunks:
            city = chunk["city"]
            if city:
                chunks_by_city[city].append(chunk)
                city_node = f"city:{city}"
                add_node(city_node, "city", city, city=city)
                attach(city_node, chunk["id"], 0.4)
            if chunk["category"]:
                section = chunk["category"]
                section_node = f"section:{section}"
                add_node(section_node, "section", section)
                attach(section_node, chunk["id"], 1.0)

        for city in self.known_cities():
            city_node = f"city:{city}"
            city_chunks = chunks_by_city.get(city, [])
            for attraction in self.extract_attractions(city):
                attr_node = f"attraction:{city}:{attraction.name}"
                add_node(attr_node, "attraction", attraction.name, city=city)
                link(city_node, attr_node, 0.5)
                category_node = f"category:{attraction.category}"
                add_node(category_node, "category", attraction.category)
                link(attr_node, category_node, 1.0)
                for chunk in city_chunks:
                    if attraction.name in chunk["content"]:
                        attach(attr_node, chunk["id"], 1.0)
            for chunk in city_chunks:
                if "美食" not in chunk["category"]:
                    continue
                for term in _extract_food_terms(chunk["content"]):
                    food_node = f"food:{city}:{term}"
                    add_node(food_node, "food", term, city=city)
                    link(city_node, food_node, 0.5)
                    attach(food_node, chunk["id"], 1.0)

    @staticmethod
    def _match_section(title: str, query: str) -> bool:
        """章节主题与查询意图匹配：如「季节与避坑」响应 query 中的「避坑」。"""
        return any(
            key in title and any(term in query for term in terms)
            for key, terms in SECTION_MATCH_TERMS.items()
        )

    def _graph_edge_count(self) -> int:
        return sum(len(neighbors) for neighbors in self._graph_edges.values()) // 2

    def _init_chroma(self) -> None:
        if not (settings.use_chroma and chromadb):
            return
        # Key 有效时用真 embedding（1024 维），否则用离线哈希（128 维）。
        # 两者维度不同，必须用不同集合名隔离，否则加载旧集合会维度冲突。
        embed_fn = build_embedding_function()
        self._embedding_name = embed_fn.name() if embed_fn else "offline_hash"
        collection_name = (
            "travel_knowledge_v3" if embed_fn else "travel_knowledge"
        )
        try:
            client = chromadb.PersistentClient(path=str(VECTORDB_DIR))
            collection = client.get_or_create_collection(
                name=collection_name,
                embedding_function=embed_fn or _HashEmbedding(),
                metadata={"hnsw:space": "cosine"},
            )
            existing = set(collection.get().get("ids", []))
            missing = [c for c in self.chunks if c["id"] not in existing]
            self._collection = collection
            if missing:
                # 真 embedding 分批写入，避免单次请求过大/超时
                self._add_chunks_to_collection(missing, batch=20 if embed_fn else len(missing))
            print(f"[RAG] Chroma 已启用，embedding={self._embedding_name}，集合={collection_name}")
        except Exception as exc:  # 向量库不可用时静默降级
            print(f"[RAG] Chroma 初始化失败，已降级为关键词检索：{exc}")
            self._collection = None

    def add_document(self, filename: str, content: str, category: str = "攻略") -> int:
        """新增知识文档并增量建索引。

        无论上传的是 txt/doc/docx/pdf，统一以 Markdown 文本落盘，
        保证 _chunk_document 与 extract_attractions 的处理逻辑一致。
        """
        name = Path(filename).stem or "自定义攻略"
        name = re.sub(r'[\\/:*?"<>|]', "_", name)  # 过滤非法文件名字符
        path = KNOWLEDGE_DIR / f"{name}.md"
        path.write_text(content, encoding="utf-8")
        self.docs[name] = content
        new_chunks = _chunk_document(content, name)
        self.chunks.extend(new_chunks)
        self._build_index()
        if self._collection is not None:
            with suppress(Exception):  # 向量库写入失败不影响关键词检索可用
                self._add_chunks_to_collection(new_chunks, batch=20)
        return len(new_chunks)

    def add_file(self, filename: str, data: bytes) -> tuple[int, str]:
        """从上传文件的原始字节解析并入库，返回 (片段数, 文件类型说明)。"""
        suffix = Path(filename).suffix.lower()
        if suffix not in {".txt", ".md", ".doc", ".docx", ".pdf"}:
            raise ParseError(
                f"不支持的文件格式 {suffix or '(无扩展名)'}，支持 txt / md / doc / docx / pdf"
            )

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir) / f"upload{suffix}"
            tmp_path.write_bytes(data)
            try:
                content = parse_file(tmp_path)
            except ParseError:
                raise
            except Exception as exc:  # 解析器未预料的异常，转成可读错误
                raise ParseError(f"文件解析失败：{exc}") from exc
        count = self.add_document(filename, content)
        return count, suffix.lstrip(".").upper()

    # ---------- 三路召回 ----------
    def _keyword_recall(self, query: str, top_n: int) -> list[tuple[str, float]]:
        """通道2：中文 bigram TF-IDF 关键词召回。"""
        q_tf = Counter(tokenize(query))
        if not q_tf:
            return []
        scores: list[tuple[str, float]] = []
        for chunk in self.chunks:
            tf = self._chunk_tf.get(chunk["id"], Counter())
            score = 0.0
            for tok, qn in q_tf.items():
                count = tf.get(tok, 0)
                if count:
                    score += (1 + math.log(count)) * self.idf.get(tok, 1.0) * qn
            if score <= 0:
                continue
            norm = sum(tf.values()) ** 0.5 or 1.0
            scores.append((chunk["id"], score / norm))
        scores.sort(key=lambda item: item[1], reverse=True)
        return scores[:top_n]

    def _vector_recall(self, query: str, top_n: int) -> list[tuple[str, float]]:
        """通道1：Chroma 向量语义召回（不可用时返回空，由其他路兜底）。"""
        if self._collection is None:
            return []
        try:
            result = self._collection.query(query_texts=[query], n_results=min(top_n, 50))
            ids = (result.get("ids") or [[]])[0]
            dists = (result.get("distances") or [[]])[0]
            scored = [
                (cid, max(0.0, 1.0 - float(dist)))
                for cid, dist in zip(ids, dists, strict=False)
                if cid in self._chunks_by_id
            ]
        except Exception:
            return []
        scored = [(cid, score) for cid, score in scored if score > 0]
        scored.sort(key=lambda item: item[1], reverse=True)
        return scored[:top_n]

    def _chunk_in_scope(self, chunk_id: str, city: str) -> bool:
        if not city:
            return True
        chunk_city = self._chunks_by_id.get(chunk_id, {}).get("city", "")
        return not chunk_city or chunk_city == city

    def _kg_recall(self, query: str, top_n: int, city: str = "") -> list[tuple[str, float]]:
        """通道3：知识图谱召回。

        先识别查询中的图谱实体（城市/景点/美食/类别/章节），
        再沿图谱边扩展一跳并收集实体关联的佐证片段。
        """
        if not self._graph_nodes:
            return []
        matched: dict[str, float] = {}
        for node_id, node in self._graph_nodes.items():
            ntype, name, node_city = node["type"], node["name"], node["city"]
            if city and node_city and node_city != city:
                continue
            if ntype == "attraction" and name in query:
                matched[node_id] = 2.0
            elif ntype == "food" and len(name) >= 2 and name in query:
                matched[node_id] = 1.8
            elif ntype == "city" and name in query:
                matched[node_id] = 1.0
            elif ntype == "category" and name in query:
                matched[node_id] = 1.5
            elif ntype == "section" and self._match_section(name, query):
                matched[node_id] = 1.2
        if not matched:
            return []

        scores: dict[str, float] = defaultdict(float)
        expandable = ("attraction", "food", "category", "section")
        for node_id, weight in matched.items():
            for chunk_id, chunk_weight in self._node_chunks.get(node_id, {}).items():
                if self._chunk_in_scope(chunk_id, city):
                    scores[chunk_id] += weight * chunk_weight
            for neighbor, edge_weight in self._graph_edges.get(node_id, {}).items():
                neighbor_node = self._graph_nodes.get(neighbor, {})
                neighbor_city = neighbor_node.get("city", "")
                if city and neighbor_city and neighbor_city != city:
                    continue
                if neighbor_node.get("type") not in expandable:
                    continue
                for chunk_id, chunk_weight in self._node_chunks.get(neighbor, {}).items():
                    if self._chunk_in_scope(chunk_id, city):
                        scores[chunk_id] += weight * edge_weight * 0.45 * chunk_weight
        return sorted(scores.items(), key=lambda item: item[1], reverse=True)[:top_n]

    # ---------- 去重融合 + 精排 ----------
    @staticmethod
    def _dedup_fuse(
        routes: dict[str, list[tuple[str, float]]],
    ) -> tuple[dict[str, float], dict[str, set[str]]]:
        """按片段 ID 去重合并三路结果：同一片段多路命中只保留一条并累计 RRF 分。"""
        fused: dict[str, float] = {}
        evidence: dict[str, set[str]] = {}
        for route, results in routes.items():
            weight = ROUTE_WEIGHTS.get(route, 1.0)
            for rank, (chunk_id, _score) in enumerate(results, start=1):
                fused[chunk_id] = fused.get(chunk_id, 0.0) + weight / (RRF_K + rank)
                evidence.setdefault(chunk_id, set()).add(route)
        return fused, evidence

    def _apply_context_boost(self, fused: dict[str, float], query: str, city: str) -> dict[str, float]:
        """目的地过滤与美食/避坑意图加权：避免串入其他城市攻略。"""
        wants_food = any(word in query for word in ("美食", "吃", "餐厅"))
        wants_tips = any(word in query for word in ("避坑", "注意", "建议"))
        boosted: dict[str, float] = {}
        for chunk_id, score in fused.items():
            chunk = self._chunks_by_id[chunk_id]
            if city and chunk["city"]:
                if chunk["city"] != city:
                    continue
                score *= 1.5
            if wants_food and "美食" in chunk["category"]:
                score *= 1.6
            if wants_tips and "避坑" in chunk["category"]:
                score *= 1.6
            boosted[chunk_id] = score
        return boosted

    def search(self, query: str, top_k: int = 6, city: str = "") -> list[RagHit]:
        """多路召回 → 去重 → Rerank 精排。

        流程：向量召回 + 关键词召回 + 知识图谱召回 → 按片段 ID 去重并 RRF 融合
        → 内容去重与上下文加权 → 取候选 →（可选）rerank 精排。
        任一路/精排异常都会自动跳过或降级，保证零 Key 也能返回结果。
        """
        if not self.chunks:
            return []
        recall_n = max(top_k * 4, 24)
        routes = {
            "vector": self._vector_recall(query, recall_n),
            "keyword": self._keyword_recall(query, recall_n),
            "kg": self._kg_recall(query, recall_n, city=city),
        }
        fused, evidence = self._dedup_fuse(routes)
        if not fused:
            return []
        boosted = self._apply_context_boost(fused, query, city)
        ranked = sorted(boosted.items(), key=lambda item: item[1], reverse=True)

        # 去重（二）：不同文档也可能存在内容完全相同的片段，保留得分最高的一条
        seen_content: set[str] = set()
        candidates: list[tuple[str, float]] = []
        for chunk_id, score in ranked:
            content = self._chunks_by_id[chunk_id]["content"].strip()
            if content in seen_content:
                continue
            seen_content.add(content)
            candidates.append((chunk_id, score))
            if len(candidates) >= max(top_k * 3, 20):
                break
        if not candidates:
            return []

        # 精排：有 reranker 时对其重排，失败或未配置则沿用融合排序
        final = candidates[:top_k]
        final_source = ""
        if self._reranker is not None:
            try:
                candidate_ids = [chunk_id for chunk_id, _ in candidates]
                docs = [self._chunks_by_id[chunk_id]["content"] for chunk_id in candidate_ids]
                reranked = self._reranker.rerank(query, docs, top_k)
                if reranked:
                    final = [
                        (candidate_ids[index], score)
                        for index, score in reranked
                        if 0 <= index < len(candidate_ids)
                    ]
                    final_source = "rerank"
            except Exception as exc:
                print(f"[RAG] rerank 失败，沿用多路融合结果：{str(exc)[:100]}")

        max_score = max((score for _, score in final), default=1.0) or 1.0
        hits: list[RagHit] = []
        for chunk_id, score in final:
            chunk = self._chunks_by_id[chunk_id]
            source = final_source
            if not source:
                routes_hit = evidence.get(chunk_id, set())
                source = next(iter(routes_hit)) if len(routes_hit) == 1 else "hybrid"
            hits.append(
                RagHit(
                    source=chunk["source"],
                    category=chunk["category"],
                    content=chunk["content"],
                    score=round(min(score / max_score, 1.0), 3),
                    score_source=source,
                )
            )
        return hits

    # ---------- 结构化素材抽取 ----------
    def extract_attractions(self, city: str) -> list[Attraction]:
        """从城市知识文档解析候选景点，供规划 Agent 组合。"""
        text = self.docs.get(city, "")
        if not text:
            return []
        attractions: list[Attraction] = []
        for line in text.splitlines():
            line = line.strip()
            if not line.startswith("- ") or "门票" not in line or "建议游玩" not in line:
                continue
            body = line[2:]
            name = body.split("：")[0].split(":")[0].strip()
            if not name:
                continue
            ticket_m = re.search(r"门票\s*(\d+(?:\.\d+)?)\s*元", body)
            duration_m = re.search(r"建议游玩\s*(\d+(?:\.\d+)?)\s*小时", body)
            open_m = re.search(r"(\d{1,2}:\d{2}\s*[-~]\s*\d{1,2}:\d{2})", body)
            area_m = re.search(r"位于([^，。]+)", body)
            ticket = float(ticket_m.group(1)) if ticket_m else 0.0
            duration = float(duration_m.group(1)) if duration_m else 2.0
            category = "人文"
            for cat, hints in CATEGORY_HINTS:
                if any(h in body for h in hints):
                    category = cat
                    break
            attractions.append(
                Attraction(
                    name=name,
                    city=city,
                    category=category,
                    duration=duration,
                    ticket=ticket,
                    popularity=round(0.55 + (0.4 if "网红" in body or "必" in body else 0.15), 2),
                    open_time=open_m.group(1) if open_m else "09:00-17:00",
                    area=area_m.group(1).strip() if area_m else "市中心",
                    description=body,
                    tags=[category, "门票" if ticket else "免费"],
                )
            )
        return attractions

    def get_city_sections(self, city: str) -> dict[str, str]:
        """按标题取城市攻略片段，用于生成美食/住宿/避坑建议。"""
        text = self.docs.get(city, "")
        sections: dict[str, str] = {}
        current = ""
        buf: list[str] = []
        for raw in [*text.splitlines(), "## __END__"]:
            line = raw.strip()
            if line.startswith("## "):
                if current:
                    sections[current] = "\n".join(buf).strip()
                current = line[3:].strip()
                buf = []
            elif current:
                buf.append(line)
        return sections

    def known_cities(self) -> list[str]:
        return [c for c in CITY_NAMES if c in self.docs]

    def stats(self) -> dict:
        return {
            "documents": len(self.docs),
            "chunks": len(self.chunks),
            "cities": self.known_cities(),
            "vector_backend": "chroma" if self._collection is not None else "keyword",
            "embedding": self._embedding_name,
            "rerank": self._reranker.name() if self._reranker else "off",
            "retrieval": "vector+keyword+kg -> dedup -> rerank",
            "graph_nodes": len(self._graph_nodes),
            "graph_edges": self._graph_edge_count(),
        }


knowledge = KnowledgeBase()
