"""运行配置。全部走环境变量，见 .env.example（唯一配置文档）。"""

from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="PRESSME_", env_file=".env", extra="ignore")

    # LLM
    llm_provider: str = "dashscope"
    dashscope_api_key: str = ""
    dashscope_model: str = "qwen-plus"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:7b"
    # 录放 mock 的回放/录制文件（PRESSME_LLM_PROVIDER=mock 时生效）
    llm_recordings: Path | None = None

    # 嵌入（provider 实现见 openspec/specs/embedding-provider）
    embedding_provider: str = "dashscope"
    dashscope_embedding_model: str = "text-embedding-v3"
    ollama_embedding_model: str = "nomic-embed-text"
    auto_embed: bool = True
    # 查询词现场嵌入：同 provider/模型/维度/查询词的短 TTL 复用；0 表示关闭
    query_embed_ttl_seconds: float = 300.0
    query_embed_cache_size: int = 128

    # 飞书同步
    feishu_app_id: str = ""
    feishu_app_secret: str = ""

    # URL 导入：单页抓取超时（规格「外部 URL 导入」默认 15s）
    url_fetch_timeout_seconds: float = 15.0

    # 面试参数（上限按主问题数计，追问不计入；见 interview-engine 规格）
    max_questions: int = 12
    max_followup_depth: int = 3
    max_context_tokens: int = 8000
    max_context_turns: int = 6
    max_answer_chars: int = 8000
    # 会话静默多久在列表里显示「已搁置」（不改状态）；报告生成被打断多久后允许补生成
    abandon_after_hours: int = 24
    report_retry_minutes: int = 5

    # 存储：唯一支持 PostgreSQL + pgvector（SQLite 已移除）
    db_url: str = "postgresql+psycopg://pressme:pressme@localhost:5432/pressme"

    # 报告 Markdown 落盘目录；重新生成时旧版归档到 history/
    report_dir: Path = Path("data/reports")

    # 前端静态目录；空表示用包内默认（src/pressme/web/dist）
    web_dir: Path | None = None


settings = Settings()
