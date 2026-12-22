# 基于 Agent 的智能旅行规划系统

大模型 Agent + RAG 检索 + 多工具调用 + Agent Loop 闭环迭代，自动生成个性化、可执行的旅行方案。

## 一、项目特点

- **双引擎智能规划**：配置大模型时启用 **ReAct 引擎**，由 LLM 通过 Function Calling 自主调用工具、决定顺序、校验后修正；未配置时自动降级为规则引擎，零 Key 也能完整运行
- **可解释的工具调用链**：前端展示 LLM 每次工具调用的参数与结果、编排理由、完整迭代轨迹；任何 LLM 故障都会自动降级并标注，不影响出方案
- **RAG 旅行知识库**：百炼 `text-embedding-v3` 真向量召回 + `qwen3-rerank` 精排两段式检索；无 Key 自动降级为哈希向量 + 关键词检索，攻略文档即数据
- **检索可解释**：每条命中标注依据（向量/关键词/混合/精排），前端知识来源页可视化相关度
- **多格式知识导入**：支持 txt / md / doc / docx / pdf，前端选文件即导入，自动解析入库
- **途牛真实数据接入**：采集的酒店均价、飞机/火车票价直接驱动预算，明细标注 `data_source=tuniu/estimate` 与数据时点；出发地为非上海时自动降级为距离估算
- **确定性交通距离**：30 城内置真实经纬度，Haversine 计算路线距离，不再随机；配置 `AMAP_KEY` 时取高德真实路线
- **多工具协同**：天气查询、距离交通规划、预算核算、景点热度筛选、行程合理性校验
- **全自动个性化**：目的地推荐、景点筛选、时序编排、美食住宿匹配、预算控制
- **可解释**：前端完整展示每一轮 Agent 思考轨迹与知识来源
- **对话式修改**：用自然语言说"第二天太赶了"就能改方案，LLM 解析意图 + 增量快速更新（秒级），对话历史持久化；保留表单修改作为备用
- **地图与时间轴**：行程动线可视化，有高德 Key 显示真实路线，无 Key 自动降级为静态示意图（功能不减）；横向时间轴展示每段时长费用
- **自选景点模式**：可手动挑选想去的景点（每天最多 3 个），AI 按清单编排行程，遗漏自动补入、多余自动移除
- **二次修改（表单）**：重新规划、景点增减、节奏切换、预算调整、补充要求
- **评测中台**：内置测试集一键批量评测，从结果质量/偏好契合/Agent 过程/RAG 工具/性能五维度自动打分，前端可视化看板
- **零 Key 可运行**：未配置大模型 API 时自动使用规则引擎，闭环流程完整保留

## 二、技术栈

| 层     | 技术                                         |
| ----- | ------------------------------------------ |
| 前端    | Vue 3 + Element Plus + Vite（组合式 API）       |
| 后端    | Python FastAPI + Pydantic                  |
| AI 核心 | LangChain / OpenAI 兼容接口（可选）+ 自研 Agent Loop |
| RAG   | Chroma + 百炼 text-embedding-v3 + qwen3-rerank 两段式；降级为哈希向量 + TF-IDF |
| 缓存    | Redis（可选）+ 内存降级                            |
| 数据    | JSON 文件历史记录 + Markdown 知识文档 + 途牛采集价格 + 30城经纬度            |

## 三、快速开始

### 方式 A：零依赖体验（推荐先看效果）

```bash
cd backend
pip install fastapi uvicorn pydantic python-dotenv httpx
python -m app.main
```

打开 <http://localhost:8000/docs> 调试接口，或 <http://localhost:8000> 查看 API 信息。

### 方式 B：完整前后端

```bash
# 终端 1：后端
cd backend
pip install -r requirements.txt
python -m app.main

# 终端 2：前端
cd frontend
npm install
npm run dev
```

浏览器打开 <http://localhost:5173。>

Windows 用户可直接双击 `start.bat`，macOS/Linux 执行 `bash start.sh`。

### 接入真实大模型（可选）

```bash
cd backend
cp .env.example .env
```

编辑 `.env`：

```ini
USE_LLM=true
LLM_API_KEY=你的密钥
LLM_BASE_URL=https://api.deepseek.com
LLM_MODEL=deepseek-chat
```

需要更真实的向量检索时，安装 `chromadb` 并设置 `USE_CHROMA=true`；需要 Redis 缓存时安装 `redis` 并设置 `USE_REDIS=true`。任一依赖缺失都会自动降级，不会导致启动失败。

## 四、系统架构

```
┌─────────────────────────────────────────────────┐
│ 用户交互层  Vue3 + Element Plus                  │
│ 需求表单 / 行程卡片 / Agent轨迹 / 预算 / 历史记录 │
└────────────────────┬────────────────────────────┘
                     │ REST
┌────────────────────▼────────────────────────────┐
│ Agent 智能层  app/core/agent.py                  │
│ 需求解析Agent → 思考 → 行动 → 观察 → 修正 → 输出 │
│ 工具调度 / 迭代控制 / 二次修改                    │
└───────┬─────────────────────────┬───────────────┘
        │                         │
┌───────▼───────────┐   ┌─────────▼───────────────┐
│ RAG 知识层         │   │ 数据服务层（工具）       │
│ Markdown 文档      │   │ 天气 / 距离交通 / 预算   │
│ 切分+向量/关键词   │   │ 热度筛选 / 合理性校验    │
│ 景点结构化抽取     │   │ Redis/内存缓存          │
└───────────────────┘   └─────────────────────────┘
```

## 五、Agent Loop 流程

1. **思考**：解析需求，判断城市范围、日均预算、游玩节奏
2. **行动**：检索 RAG 知识库，调用天气、交通、热度工具，编排初版行程
3. **观察**：校验每日时长、跨区通勤、预算、天气匹配、类型多样性
4. **修正**：自动删减高负荷项目、替换超预算景点、合并同区域、补充雨天备选
5. **循环**：最多迭代 `MAX_ITERATIONS` 轮（默认 6），通过校验后输出

每一轮都生成 `IterationStep` 记录，前端「Agent 思考过程」标签页可查看完整轨迹。

### 双引擎模式

- **ReAct 引擎（`mode=llm`）**：配置 Key 后启用。LLM 在循环中自主决定调用以下工具（Function Calling），并依据观察结果修正方案，直到校验通过：

  | 工具 | 能力 |
  | ---- | ---- |
  | `search_knowledge` | 检索 RAG 攻略片段 |
  | `query_weather` | 查询天气与游玩建议 |
  | `plan_transport` | 估算城际交通时长/费用 |
  | `rank_attractions` | 按偏好预算筛选景点 |
  | `validate_itinerary` | 校验强度/预算/跨区/天气 |
  | `calculate_budget` | 核算预算并给省钱建议 |

- **规则引擎（`mode=rule`）**：零 Key 或 ReAct 失败时自动启用，`PlanResponse.fell_back=true` 标识降级。历史方案 JSON 完全兼容。
- 说明：ReAct 模式会真实消耗 Token，单次规划耗时约 1~2 分钟（取决于模型与迭代轮数）；规则引擎秒级完成、不消耗 Token。

## 六、主要接口

| 方法     | 路径                      | 说明                 |
| ------ | ----------------------- | ------------------ |
| GET    | `/api/health`           | 系统状态（LLM/RAG/缓存模式） |
| POST   | `/api/plan`             | 生成旅行方案（传 `selected_attractions` 即自选景点模式） |
| POST   | `/api/modify`           | 二次修改方案（表单）       |
| POST   | `/api/chat/modify`      | 对话式修改（自然语言，增量快速响应） |
| GET    | `/api/chat/{plan_id}`   | 读取方案的对话历史         |
| GET    | `/api/config`           | 前端配置（高德/对话功能开关） |
| GET    | `/api/history`          | 历史方案列表             |
| GET    | `/api/history/{id}`     | 读取历史方案             |
| DELETE | `/api/history/{id}`     | 删除历史方案             |
| POST   | `/api/knowledge/upload` | 导入知识文档（纯文本）       |
| POST   | `/api/knowledge/upload-file` | 上传文件导入（txt/md/doc/docx/pdf） |
| GET    | `/api/knowledge/stats`  | 知识库统计              |
| GET    | `/api/cities`           | 已支持城市              |
| GET    | `/api/tools`            | 可用工具列表（Function Calling Schema） |
| GET    | `/api/plan/{id}/trace`  | 查看方案的工具调用链与思考轨迹 |
| GET    | `/api/eval/cases`       | 查看内置评测用例集        |
| GET    | `/api/eval/config`      | 评测环境信息（是否支持大模型模式）|
| POST   | `/api/eval/run`         | 执行批量评测             |
| GET    | `/api/eval/report`      | 读取最近一次评测报告       |

请求示例：

```bash
curl -X POST http://localhost:8000/api/plan \
  -H "Content-Type: application/json" \
  -d '{"destination":"成都","origin":"上海","days":3,"budget":4000,"transport":"高铁","preferences":["美食","人文"],"pace":"适中"}'
```

## 七、评测中台

系统内置一套**客观评测中台**：用 14 个覆盖不同城市/预算/偏好/节奏/出行方式的测试用例批量跑规划引擎，从五个维度自动打分，全部由规则计算得出，**不消耗 Token、结果可复现**。

**使用方式**：前端顶部点「评测中台」→ 选模式 →「开始评测」；或调接口：

```bash
# 规则模式（秒级、免费，默认）
curl -X POST http://localhost:8000/api/eval/run -H "Content-Type: application/json" -d '{"mode":"rule"}'

# 大模型模式（用当前 .env 的模型逐个真实规划，耗时数十秒）
curl -X POST http://localhost:8000/api/eval/run -H "Content-Type: application/json" -d '{"mode":"llm"}'

# 只跑指定用例
curl -X POST http://localhost:8000/api/eval/run -H "Content-Type: application/json" -d '{"mode":"rule","case_ids":["c11","c12"]}'
```

**五大维度与指标**（每项 0~100 分，含判定依据，可在前端展开看明细）：

| 维度 | 指标 |
| --- | --- |
| 结果质量 | 行程完整性（天数/槽位填充）、预算合规（明细自洽/是否超支）、节奏匹配（负荷与 pace 对应） |
| 偏好契合 | 偏好命中率、避坑遵守、多样与去重 |
| Agent 过程 | 迭代收敛（几轮达标/是否撞上限）、修正有效性（问题数递减）、阶段完整性 |
| RAG 与工具 | 城市知识库命中/召回、五类工具调用覆盖 |
| 性能 | 单次规划时延（分优秀/良好/及格档） |

端到端汇总为「综合得分」，报告持久化在 `backend/data/eval/report.json`。主观质量（可读性/创意）不在自动评测范围——那需要额外的 LLM 裁判，成本高且不稳定。

**扩展评测**：在 `backend/app/eval/datasets.py` 的 `CASES` 里加用例；在 `backend/app/eval/metrics.py` 里加指标函数并注册到 `DIMENSIONS`。

## 八、项目结构

```
travel-planner/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI 入口
│   │   ├── config.py            # 配置与自动降级
│   │   ├── models.py            # Pydantic 领域模型
│   │   ├── api/
│   │   │   ├── routes.py        # 业务 REST 接口
│   │   │   └── eval_routes.py   # 评测中台接口
│   │   ├── core/
│   │   │   ├── agent.py         # Agent Loop 核心
│   │   │   └── prompts.py       # LLM Prompt 模板
│   │   ├── rag/knowledge.py     # RAG 知识库与检索
│   │   ├── tools/               # 五类工具
│   │   ├── eval/                # 评测中台
│   │   │   ├── metrics.py       # 客观指标计算
│   │   │   ├── datasets.py      # 内置测试集
│   │   │   └── runner.py        # 批量执行引擎
│   │   └── cache/cache.py       # Redis / 内存缓存
│   ├── scripts/                 # 途牛数据采集脚本
│   │   ├── collect_tuniu.py     # 批量采集酒店/线路/交通
│   │   ├── collect_tickets_slow.py  # 低速补采门票（避限流）
│   │   └── build_knowledge_docs.py  # 数据转知识库文档
│   └── data/
│       ├── knowledge/           # 旅行攻略文档（含途牛实时参考章节）
│       ├── tuniu/city_data.json # 途牛采集原始数据（带缓存）
│       └── eval/report.json     # 最近一次评测报告
├── frontend/
│   └── src/App.vue              # 主界面
├── start.bat / start.sh         # 一键启动
└── README.md
```

## 九、扩展方式

- **增加城市**：在 `backend/data/knowledge/` 新增 `城市名.md`，按现有文档格式写「核心景点 / 美食推荐 / 住宿区域 / 季节与避坑」四个 `##` 段落，系统自动识别并纳入规划
- **导入自有攻略**：点顶部「知识库」按钮，可上传 txt / md / doc / docx / pdf 文件，系统自动解析并入库；也可粘贴纯文本。单文件上限 10MB。依赖说明：
  - `.txt` / `.md`：零依赖，自动识别 UTF-8 / GBK 编码
  - `.docx`：需 `pip install python-docx`
  - `.pdf`：需 `pip install pypdf`（仅支持文字型 PDF，扫描件请先 OCR）
  - `.doc`（旧版）：需本机装 Microsoft Word（走 COM）或 antiword；**建议先用 Word 另存为 `.docx`**
  - 解析时会自动识别「核心景点 / 美食推荐 / 住宿区域 / 避坑」等章节词并补成标题，景点条目按 `名称：门票X元，HH:MM-HH:MM，类别，建议游玩X小时，位于XX` 格式书写可被结构化抽取
- **刷新途牛真实数据**：知识库各城市文档末尾的「途牛实时参考」章节含真实门票起价、酒店价格区间、当地线路、出发地交通票价，由脚本采集生成。刷新方法（需先安装并授权 tuniu-cli，`source=workbuddy`）：
  ```bash
  cd backend
  python scripts/collect_tuniu.py                  # 采集酒店/线路/交通（约2分钟）
  python scripts/collect_tickets_slow.py           # 低速补采门票（避开接口限流）
  python scripts/build_knowledge_docs.py           # 生成/更新城市文档补充章节
  ```
  价格均为采集时点起价，仅供参考，实际以途牛实时查询为准。脚本带本地缓存（`data/tuniu/cache.json`）与失败重试，可反复执行；门票接口限流严格，故单独低速补采
- **接真实天气/地图**：在 `.env` 填写 `WEATHER_API_KEY` / `AMAP_KEY`，工具层自动切换真实接口，失败回退模拟数据
- **换 embedding 模型**：将 `app/rag/knowledge.py` 中的 `_HashEmbedding` 替换为真实的 embedding function
- **调整迭代策略**：修改 `MAX_ITERATIONS` 或 `app/tools/validator.py` 中的校验规则

## 十、说明

本项目默认使用模拟数据（天气、交通、门票）以保证离线可运行，适合课程设计与原型演示。生产环境请接入真实 API 并补充数据来源标注。
