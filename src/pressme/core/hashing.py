"""跨通道唯一的题目指纹。

规格见 question-bank Domain Model：`SHA-256(UTF-8(title + "\\n" + body))`。
所有导入通道与 seed 脚本 MUST 共用本函数，否则跨通道去重失效。
"""

from __future__ import annotations

import hashlib


def content_hash(title: str, body: str) -> str:
    return hashlib.sha256(f"{title}\n{body}".encode()).hexdigest()
