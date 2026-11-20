# <change-id> · 规格增量

对 `openspec/specs/<capability>/spec.md` 的具体改动。三类标记：`ADDED` / `MODIFIED` / `REMOVED`。
每条都要给出完整的 Requirement 与 Scenario 文本，不要只写「增加一条要求」。

## ADDED · `<capability>`

### Requirement: <标题>

<一句话说明系统 MUST/SHALL 做什么。>

#### Scenario: <场景名>

- **WHEN** <前置条件>
- **THEN** <可观测结果>

## MODIFIED · `<capability>`

### Requirement: <原标题>

**原文**：<贴出被替换的句子>

**改为**：<新句子>

**理由**：<为什么必须改，以及不改会怎样>

## REMOVED · `<capability>`

### Requirement: <原标题>

**删除理由**：<该要求已失效 / 已被哪条取代>

## 兼容性

<!-- 是否破坏既有契约？前端/脚本/历史数据是否受影响？给出迁移或降级路径。 -->
