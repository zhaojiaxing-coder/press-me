"""面试类型定义。

契约见 openspec/specs/interview-engine/spec.md「面试类型可扩展」：
- 类型只决定 prompt 模板与选题信号，不改变状态机与评估管线；
- 新增类型 = 新定义 + TYPES 注册，session.py / grader.py 零修改。
- 当前唯一实现：technical（技术面）。behavioral（行为面）为预留。
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class InterviewType:
    key: str
    display_name: str
    persona: str  # 面试官人设 prompt
    opening: str  # 开场白
    uses_question_bank: bool  # 是否走题库检索
    uses_resume_projects: bool  # 是否生成项目深挖题


TECHNICAL = InterviewType(
    key="technical",
    display_name="技术面",
    persona=(
        "你是一位严谨的后端技术面试官，考察候选人对计算机基础的准确理解与项目经验的真实性。"
        "提问简洁、一次只问一个点；候选人回答模糊时必须追问细节；"
        "发现回答停留在表面时要往原理层深挖；发现编造痕迹要当面指出并要求给出可验证的细节。"
    ),
    opening="我们先从基础开始。不用紧张，答不确定的可以直接说不确定，我们一层层来。",
    uses_question_bank=True,
    uses_resume_projects=True,
)

TYPES: dict[str, InterviewType] = {t.key: t for t in (TECHNICAL,)}
