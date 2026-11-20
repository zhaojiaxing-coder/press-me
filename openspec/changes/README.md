# openspec/changes · 变更流程

`AGENTS.md` 要求「新功能先建变更，规格 review 通过再写码」。本目录就是变更的落地位置。

## 一次变更 = 一个目录

```
openspec/changes/<change-id>/
├── proposal.md      # 为什么做、影响哪些能力、被否方案
├── specs-delta.md   # 对现行规格的增删改（ADDED / MODIFIED / REMOVED）
└── tasks.md         # 可勾选的实施清单（含验证命令）
```

`<change-id>` 用内容描述式短横线命名（例：`hybrid-retrieval-pgvector`），不要用序号。

## 流程

1. 复制 `_template/` 建目录，填 `proposal.md`；
2. 在 `specs-delta.md` 写出对 `openspec/specs/<capability>/spec.md` 的具体改动（写清 Requirement 与 Scenario 的增删）；
3. 跑 `make ci` 确认基线是绿的，再改代码；
4. 按 `tasks.md` 逐条实施，每完成一条就勾掉；
5. 全绿后把 `specs-delta.md` 合入现行规格，删除本变更目录——**现行规格是唯一事实源，变更目录不长期保留**。

## 边界

- 只改文档（笔误、措辞）不需要变更目录；
- 改动现行规格的语义（MUST/SHALL 的含义）**必须**先走变更；
- 一个变更只解决一件事；顺手改动写进 `tasks.md` 的「顺带」小节，不要混进 `specs-delta.md`。
