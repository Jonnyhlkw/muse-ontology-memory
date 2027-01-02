# muse-ontology-memory

[English](README.md) | 简体中文

给 AI 智能体的本体 SQLite 记忆：类型化关系、推理、双时间事实、矛盾扫描、模糊召回、联想召回、热度与遗忘，全部装在一个文件里，零依赖。

你的智能体的 MEMORY.md 是散文。散文答不了「10 月 1 日那天我们相信的是什么」「哪些事实互相矛盾」「这个账号两跳之外连着什么」。这个账本能，靠纯 SQL。

## 它能做什么

- **类型化实体与关系**：12 种实体类型、18 种关系，每种关系声明定义域、值域、逆关系和传递性。注册表开放，运行时用 `add_type` / `add_relation` 扩展并持久化。
- **推理**：逆关系和传递闭包现算不落库。种子事实保持干净，派生事实读取时计算。
- **双时间事实**：`valid_from` / `valid_to` / `recorded_at`。新事实关闭旧事实而不是删除它。可以查「现在的真相」，也可以查「某个时刻的认知」。
- **一致性检查**：类型违规、定义域/值域越界、时间区间错误、传递环。确定性规则，不用大模型当裁判。
- **矛盾扫描**：函数型关系（OWL FunctionalProperty 语义：只能有一个不同的活跃值——到期日、额度、余额、状态）出现多个不同活跃值时自动标记；同值重复算重复不算矛盾，多值关系不误报。`set_functional(name, False)` 可开关任意关系；旧版本建的库打开时一次性修复（SQLite `user_version` 迁移），不覆盖你之后的配置。
- **全文搜索**：FTS5 加应用层 CJK bigram 展开（Lucene CJKAnalyzer 语义），中文/日文/韩文任意长度都按精确子串命中——包括 unicode61 永远搜不到、trigram（需 ≥3 字）结构性漏掉的 2 字词；拉丁词按前缀命中。旧库打开时一次性重建 FTS 索引（`user_version` 迁移）。
- **模糊召回**：字符 n-gram TF-IDF 余弦，不用向量嵌入、不用 API Key。打错字、只记得半个词也能命中。排序融合相关性 × 置信度 × 时间衰减。内存 gram 倒排索引（Lucene/FTS5 trigram 式候选剪枝）让延迟不随账本增长：top-5 结果逐条一致，10,000 条事实时快约 10 倍（中位 688ms → 72ms）。
- **联想召回**：实体图上的个性化 PageRank（HippoRAG 式）。给一个种子实体，返回按亲疏排序的邻域。
- **热度与遗忘**：每次召回给实体加热；强度按遗忘曲线衰减；快消失的事实先排队提炼成教训，再归档。
- **链接演化**：新实体进来时，自动建议与最近邻建立 `relatedTo` 链接。
- **热区索引**：常驻加载区每个实体只占一行，正文留在数据库里。实测：44 行索引 1.3k 字符，对比全文 Markdown 34k 字符；同等准确率下，查询返回的字符量只有文本搜索的 2.3%。
- **别名与置信度**：名称变体写入时归一、读取时解析；事实带置信度，查询可按置信度过滤。
- **命令行**：`python3 ontology_memory.py brain.db query|similar|associate|hot|check|export`
- **JSON 导出/导入**：schema 随数据一起导出（pg_dump 式）：类型、关系（functional/transitive/symmetric/inverse）、实体、带 `recorded_at` 的事实、别名与热度全部无损往返，`set_functional` 开关也保留；旧版无 schema 的导出仍可导入。你的记忆是你的，不锁定。
- **MCP 服务器**：`mcp_server.py`，零依赖 stdio，7 个工具含写入。任何 MCP 客户端都能查询和更新账本。坏调用打不死服务器：协议错误（未知 method/工具、坏 JSON）返回 JSON-RPC error 帧，工具错误（缺参数/参数类型错）返回点名问题的 `isError` 结果——官方 MCP SDK 双错误通道语义，手写实现。

压测 10,000 条事实：精确查询 1 毫秒，模糊召回约 0.5 秒，联想召回约 0.1 秒，热区索引 17 毫秒。

## 用法

```python
from ontology_memory import OntologyMemory
m = OntologyMemory("brain.db")
m.entity("keenable", "Platform")
m.entity("keenable-acct", "Account")
m.fact("keenable-acct", "claimedFrom", "keenable", "2026-12-29")
m.similar("keenable到期")          # 模糊召回
m.associate("keenable")            # PageRank 邻域
m.contradictions()                 # 函数型关系冲突
m.check_consistency()              # 确定性审计
print("\n".join(m.hot_index()))    # 热区索引行
```

## 设计取舍

- **不做自动提取。** 大模型提取又贵又污染种子；一颗错种子会推理出一片错邻域。事实要么手动录入，要么作为低置信候选，必须过一致性与矛盾两道门，再经人工确认才能转正。
- **推理现算，不落库。** 修好种子，所有派生事实自己跟着修好。
- **Markdown 是正文，这个是核对层。** 定期扫描，矛盾人工裁决，再写回。

## 致谢

灵感来自 @hAru_mAki_ch 的本体 SQLite 实验（17 种类型、20 种关系、51 条显式事实推理出 1,944 条）：https://x.com/hAru_mAki_ch/status/2138279358381133925 。机制借鉴 Graphiti（双时间）、mem0（实体去重）、Cognee（图与向量混合）、Letta（分层热区）、HippoRAG（联想 PageRank）、MemoryOS（热度）、A-MEM（链接演化）、LightRAG（双层）、Mnemos（遗忘曲线、教训提炼）、Lucene/FTS5 trigram 倒排索引候选剪枝、OWL FunctionalProperty 语义（YantrikDB/Cognee 式只标单值关系矛盾）、Lucene CJKAnalyzer 式 CJK bigram 搜索、pg_dump 式 schema-in-dump 导出（ClawGraph 式全图+本体导出）、MCP Python SDK 双错误通道语义。干净实现，MIT 协议。
