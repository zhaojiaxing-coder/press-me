# <change-id> · 实施清单

每条都要能独立验证。写完一条勾一条，不要批量勾。

## 准备

- [ ] 读对应 `openspec/specs/<capability>/spec.md` 与 `docs/architecture.md` §6
- [ ] `make ci` 基线全绿

## 代码

- [ ] <文件/模块>：<做什么>
- [ ] <文件/模块>：<做什么>

## 测试

- [ ] 用例：<名称> —— 覆盖 <哪条 Scenario>
- [ ] 变异验证：<拿掉哪段实现> → 该用例必须翻红

## 文档

- [ ] `specs-delta.md` 合入现行规格
- [ ] `docs/todo.md` 增删对应条目
- [ ] README / AGENTS 若口径变化则同步

## 顺带（不算在本次验收内）

- [ ] <顺手发现的小问题，记进 todo 而不是当场改>
