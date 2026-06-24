"""pytest 公共夹具"""

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import get_settings


@pytest.fixture
def settings_data_dir(tmp_path, monkeypatch):
    """把 data_dir 指向临时目录，隔离磁盘副作用。"""
    settings = get_settings()
    monkeypatch.setattr(settings, "data_dir", str(tmp_path))
    return tmp_path


@pytest.fixture
def db_session():
    """独立的内存 SQLite 会话，建好全部表。"""
    from app.db import Base
    from app.models import entities  # noqa: F401 注册模型

    engine = create_engine(
        "sqlite:///:memory:", connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    session = Session()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture
def perf_db(monkeypatch):
    """把 app.perf 的写库会话指向独立内存库，并返回可查询的 sessionmaker。"""
    from app.db import Base
    from app.models import entities  # noqa: F401 注册模型

    engine = create_engine(
        "sqlite:///:memory:", connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    import app.perf as perf

    monkeypatch.setattr(perf, "_session_factory", Session)
    return Session
