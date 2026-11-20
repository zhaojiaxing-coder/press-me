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

    # 嵌入（provider 实现见 openspec/specs/embedding-provider）
    embedding_provider: str = "dashscope"
    dashscope_embedding_model: str = "text-embedding-v3"
    ollama_embedding_model: str = "nomic-embed-text"
    auto_embed: bool = True

    # 飞书同步
    feishu_app_id: str = ""
    feishu_app_secret: str = ""

    # 面试参数（上限按主问题数计，追问不计入；见 interview-engine 规格）
    max_questions: int = 12
    max_followup_depth: int = 3
    max_context_tokens: int = 8000
    max_context_turns: int = 6
    max_answer_chars: int = 8000

    # 存储
    db_path: Path = Path("data/pressme.db")

    # 前端静态目录；空表示用包内默认（src/pressme/web/dist）
    web_dir: Path | None = None


settings = Settings()
