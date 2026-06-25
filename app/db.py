"""数据库连接"""

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import get_settings

settings = get_settings()

connect_args = {}
if settings.database_url.startswith("sqlite"):
    connect_args = {"check_same_thread": False}

engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,
    connect_args=connect_args,
)

if settings.database_url.startswith("sqlite"):

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_conn, _):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    """开发便捷初始化：直接建表 + 兜底补字段。

    Schema 变更的权威方式是 Alembic（见 migrations/，``alembic upgrade head``）；
    这里的 create_all + _migrate_sqlite 仅用于零配置本地启动和老库兼容兜底。
    """
    from app.models import entities  # noqa: F401

    Base.metadata.create_all(bind=engine)
    _migrate_sqlite()


def _migrate_sqlite():
    """兜底：为已有 SQLite 库补充新增字段（Alembic 之外的安全网）"""
    if not settings.database_url.startswith("sqlite"):
        return
    from sqlalchemy import inspect, text

    inspector = inspect(engine)
    if "bid_tasks" not in inspector.get_table_names():
        return
    cols = {c["name"] for c in inspector.get_columns("bid_tasks")}
    alters = []
    if "domain" not in cols:
        alters.append("ALTER TABLE bid_tasks ADD COLUMN domain VARCHAR(64)")
    if "confirm_comment" not in cols:
        alters.append("ALTER TABLE bid_tasks ADD COLUMN confirm_comment TEXT")
    if "knowledge_chunks" in inspector.get_table_names():
        chunk_cols = {c["name"] for c in inspector.get_columns("knowledge_chunks")}
        if "review_status" not in chunk_cols:
            alters.append(
                "ALTER TABLE knowledge_chunks ADD COLUMN review_status VARCHAR(16) DEFAULT 'pending'"
            )
    # model_configs 表（整表新建由 create_all 处理，这里只做列补丁）
    if "model_configs" in inspector.get_table_names():
        mc_cols = {c["name"] for c in inspector.get_columns("model_configs")}
        if "embedding_model" not in mc_cols:
            alters.append(
                "ALTER TABLE model_configs ADD COLUMN embedding_model VARCHAR(128)"
            )
        if "description" not in mc_cols:
            alters.append(
                "ALTER TABLE model_configs ADD COLUMN description TEXT"
            )

    if not alters:
        return
    with engine.begin() as conn:
        for sql in alters:
            conn.execute(text(sql))
