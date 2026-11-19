"""运行配置。全部走环境变量，见 .env.example。"""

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

    # 飞书同步
    feishu_app_id: str = ""
    feishu_app_secret: str = ""

    # 面试参数
    max_turns: int = 12
    max_followup_depth: int = 3

    # 存储
    db_path: Path = Path("data/pressme.db")


settings = Settings()
