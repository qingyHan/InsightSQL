from collections.abc import Generator, Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import NullPool

from app.core.config import Settings, get_settings


class Base(DeclarativeBase):
    """Base declarative model."""


def _build_engine_kwargs(
    database_url: str, settings: Settings
) -> tuple[dict[str, object], dict[str, object]]:
    """Construct (engine_kwargs, connect_args) based on the target database.

    SQLite 路径保持当前测试环境策略：测试环境走 NullPool，保留 check_same_thread / timeout。
    非 SQLite 路径 (Postgres / MySQL) 应用连接池保护 5 件套：pool_pre_ping 防
    “服务器连接已关闭”间歇报错；pool_recycle 主动重建过 wait_timeout 的连接；
    pool_size / max_overflow 控制并发容量；pool_timeout 控制背压下等连接超时。
    """
    engine_kwargs: dict[str, object] = {}
    connect_args: dict[str, object] = {}
    if database_url.startswith("sqlite"):
        # SQLite 是文件/内存级访问，没有"长闲置"语义，连接池配置无意义。
        connect_args = {"check_same_thread": False, "timeout": 30}
        if settings.app_env == "test":
            engine_kwargs["poolclass"] = NullPool
    else:
        # 生产 MySQL/Postgres 必备的连接池保护。
        # 不显式提 poolclass → 走 SQLAlchemy 默认 QueuePool。
        engine_kwargs["pool_pre_ping"] = settings.db_pool_pre_ping
        engine_kwargs["pool_recycle"] = settings.db_pool_recycle_seconds
        engine_kwargs["pool_size"] = settings.db_pool_size
        engine_kwargs["max_overflow"] = settings.db_max_overflow
        engine_kwargs["pool_timeout"] = settings.db_pool_timeout_seconds
    return engine_kwargs, connect_args


settings = get_settings()
engine_kwargs, connect_args = _build_engine_kwargs(settings.system_database_url, settings)
engine = create_engine(
    settings.system_database_url, future=True, connect_args=connect_args, **engine_kwargs
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def session_scope() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
