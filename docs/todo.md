# press-me · 待办台帐

本文件是**唯一待办清单**：`docs/architecture.md` §6 只记「骨架 vs 目标形态」的实现差距，本文件记文档层、产品层与已知缺口。完成一项就删掉该项，不留「已完成」区。

记录格式：`级别 | 项 | 阻塞条件 / 判定标准`。级别：P1 = 会导致返工或口径失效，P2 = 精度与体例，P3 = 可选。

## P1

| 项 | 阻塞条件 / 判定标准 |
|---|---|
| EmbeddingProvider 未实现 | 向量通道与 `<=>` 查询已就位，但没有任何东西产出 query 向量：需 DashScope/Ollama 实现 + `POST /api/bank/embed`（202 + `GET /api/bank/jobs/{id}` 已在规格定稿）。这是「混合检索」目前唯一的缺口 |
| HNSW 参数与召回验证 | 索引已建（`vector_cosine_ops`），1 万条实测 0.5ms；但 ANN 是近似检索：需用 20 条标注查询对比「索引 vs `enable_indexscan=off`」的结果重合率，再定 `hnsw.ef_search`。`WHERE excluded/topic` 与 ANN 组合会掉召回，必要时改用 iterative scan |
| 画像页 JSON 原地校正 | 依赖 `/api/profiles`（PDF 解析 + PATCH）。API 未实现前只能读不能改，属 resume-profile 能力范围 |
| 评分校准集（第 7 能力 `eval`） | 依赖真实 LLM 调用：20 条人工标注回答、`temperature=0`、同输入 3 次方差 ≤0.3、决策一致；同时给出「feedback 是否升级为独立调用」的判据（≥30% 轮次被判「无信息量」则升级） |
| Docker 未实测 | `make ci` 已覆盖 wheel 自检，但「构建镜像 → 起容器 → `/api/bank/stats` total ≥ 20 → `/api/meta` 可读」这条链仍未在本机跑过（docker daemon 未启动）。需在有 docker 的机器上补一次并记结果 |

## P2

| 项 | 阻塞条件 / 判定标准 |
|---|---|
| CI 未接 Gitee GO | `make ci`（ruff + mypy + pytest + vue-tsc + vitest + wheel）已可一条命令跑完，但平台侧流水线尚未配置；接入时直接调用该目标，不另写脚本 |
| 前端组件级用例 | 纯函数层已覆盖（SSE 分帧 5 条、输入判定 11 条）；仍缺「报告页渲染缺失轮 / 会话页追问缩进」这类组件级断言，需要 `@vue/test-utils` |
| README 缺演示物 | 无对话截图 / GIF。属素材问题，需要真实会话跑通后截一张 |
| 单场费用提示 | token 用量已记入 Turn 与报告；仍缺硬上限与超额告警，依赖引擎落地 |
| 结构重组（域优先能力包） | 目标结构与依赖规则见 architecture §4；分期 P1–P3、结构守护测试与验收见 `openspec/changes/restructure-domain-packages/`。与另一会话协调窗口执行，每期独立过 `make ci` |

## P3（产品扩展，暂不做）

| 项 | 为什么不现在做 |
|---|---|
| `drill` 复训闭环（弱项 → 1/3/7 天重排） | 依赖 report 先落地；报告目前还是空的，训练集无从生成 |
| JD 定向面试（JobTarget 作为第三路选题信号） | 需先有可用的检索与题库，否则权重乘子无处施力 |
| 语音输入 / 表达维度效度 | 纯文本输入下 `communication` 测的是写作；要么改维度名，要么加 ASR。属产品定位决定，非规格缺陷 |
| 深色模式 / 移动端 | 已写入 project.md 范围边界（明确不做） |
| 关键词通道可换 `tsvector` | 现在是自写 BM25（中文 bigram，零依赖、确定性强）。PG 的 `tsvector/GIN` 或 `pg_trgm` 召回质量更好，但中文分词仍要选型——属「向量跑通后」的第二步优化，不急着做 |
