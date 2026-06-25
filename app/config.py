"""智能标书平台 - 应用配置"""

from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "智能标书平台"
    # 默认 True 便于零配置本地启动；生产部署务必设 DEBUG=false，
    # 届时 check_production_security 会强制要求修改默认口令/密钥。
    debug: bool = True

    # 数据库（P0 默认 SQLite，生产可切换 PostgreSQL）
    database_url: str = "sqlite:///./data/bid_platform.db"

    # Redis / Celery
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/1"
    celery_result_backend: str = "redis://localhost:6379/2"

    # Elasticsearch
    elasticsearch_url: str = "http://localhost:9200"
    es_index_materials: str = "bid_materials"
    es_index_solutions: str = "bid_solutions"

    # Qdrant 向量库
    qdrant_url: str = "http://localhost:6333"
    qdrant_collection: str = "bid_chunks"
    embedding_dim: int = 384

    # P0：auto=有 ES/Qdrant 则用，否则本地降级
    search_backend: str = "auto"  # auto | elasticsearch | local
    embedding_backend: str = "local"  # local | openai
    use_llm_metadata: bool = False

    # MinIO 对象存储
    minio_endpoint: str = "localhost:9000"
    minio_access_key: str = "minio"
    minio_secret_key: str = "minio123456"
    minio_bucket: str = "bid-documents"
    minio_secure: bool = False

    # LLM
    llm_api_base: str = "https://api.openai.com/v1"
    llm_api_key: str = ""
    llm_model: str = "gpt-4o"
    embedding_model: str = "text-embedding-3-large"

    # 业务
    chunk_size: int = 800
    chunk_overlap: int = 120
    match_top_k: int = 5
    match_score_threshold: float = 0.15
    data_dir: str = "./data"
    use_celery: bool = False

    # OCR（表格/扫描件解析；重依赖隔离在独立 paddle-ocr 服务）
    ocr_enabled: bool = True
    ocr_service_url: str = "http://localhost:8001"
    ocr_timeout: int = 120
    ocr_scanned_char_threshold: int = 20

    # 管理员登录
    admin_username: str = "admin"
    admin_password: str = "admin123"
    auth_secret: str = "bid-platform-dev-secret-change-me"

    # CORS：逗号分隔的允许来源；默认仅本地开发端口
    cors_origins: str = "http://localhost:5173,http://localhost:8000"

    # 性能/成本埋点（先测量后优化）；生产可经环境变量关闭
    perf_tracking: bool = True
    # 美元 / 1K tokens，(输入, 输出)；未知模型成本留空
    llm_prices: dict[str, tuple[float, float]] = {
        "gpt-4o": (0.0025, 0.010),
        "gpt-4o-mini": (0.00015, 0.0006),
        "text-embedding-3-large": (0.00013, 0.0),
    }

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def ocr_cache_dir(self) -> str:
        from pathlib import Path

        return str(Path(self.data_dir) / "ocr_cache")


# 默认占位值，生产模式（debug=False）下必须被覆盖
_DEFAULT_SECRETS = {
    "auth_secret": "bid-platform-dev-secret-change-me",
    "admin_password": "admin123",
}


def check_production_security(settings: "Settings") -> None:
    """生产模式下若仍使用默认弱口令/密钥则报错，避免静默上线。"""
    if settings.debug:
        return
    insecure = [
        name
        for name, default in _DEFAULT_SECRETS.items()
        if getattr(settings, name) == default
    ]
    if insecure:
        raise ValueError(
            "检测到默认安全配置未修改: "
            + ", ".join(insecure)
            + "。请在 .env / 环境变量中设置强随机值（或仅开发环境保持 DEBUG=true）。"
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
