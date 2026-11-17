"""
app/db/session.py

功能：
    med_qa 项目的数据库连接管理。
    - 读 .env 构造 DATABASE_URL，创建 SQLAlchemy engine 和 SessionLocal；
    - 提供 get_db() 生成器，供 FastAPI Depends 注入；
    - 提供 get_session() 上下文管理器，供 pipeline、脚本等非路由代码使用。

职责边界（重要）：
    - 本文件只负责“连接”，不负责“建表”。
    - 建表、索引、触发器、全文检索全部在 app/db/ddl.sql 中，由 psql 手动执行。
    - 本文件不调用 Base.metadata.create_all()，不执行任何 DDL。
    - app/db/models.py 是 ddl.sql 的 Python 映射，只用于 ORM 查询，不作为建表依据。

真相源约定：
    ddl.sql 是 schema 的唯一真相源。改表先改 ddl.sql 并执行，
    再同步修改 models.py 使映射一致。两者冲突时以 ddl.sql 为准。

使用示例：
    # FastAPI 路由
    from fastapi import Depends
    from sqlalchemy.orm import Session
    from app.db.session import get_db

    @router.post("/documents")
    def create_doc(db: Session = Depends(get_db)):
        ...

    # pipeline / 脚本
    from app.db.session import get_session
    with get_session() as db:
        ...
"""
import os
from contextlib import contextmanager
from pathlib import Path
from typing import Generator

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

# ------------------------------------------------------------
# 环境变量：从项目根目录的 .env 读取
# ------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
ENV_PATH = PROJECT_ROOT / ".env"
load_dotenv(dotenv_path=ENV_PATH)


# ------------------------------------------------------------
# 数据库连接配置
# ------------------------------------------------------------
DB_CONFIG = {
    "host": os.getenv("PG_HOST", "localhost"),
    "port": int(os.getenv("PG_PORT", "5432")),
    "database": os.getenv("MED_QA_DB_NAME", "med_qa"),
    "user": os.getenv("PG_USER", "bina"),
    "password": os.getenv("PG_PASSWORD", ""),
}

DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL:
    DB_CONFIG = {
        "host": os.getenv("PG_HOST", "localhost"),
        "port": int(os.getenv("PG_PORT", "5432")),
        "database": os.getenv("MED_QA_DB_NAME", "med_qa"),
        "user": os.getenv("PG_USER", "bina"),
        "password": os.getenv("PG_PASSWORD", ""),
    }
    DATABASE_URL = (
        f"postgresql+psycopg2://{DB_CONFIG['user']}:{DB_CONFIG['password']}"
        f"@{DB_CONFIG['host']}:{DB_CONFIG['port']}/{DB_CONFIG['database']}"
    )


# ------------------------------------------------------------
# engine + SessionLocal
# ------------------------------------------------------------
engine = create_engine(
    DATABASE_URL,
    pool_size=5,
    max_overflow=10,
    pool_pre_ping=True,   # 取连接前 ping 一下，避免拿到已断开的连接
    echo=False,           # 调试 SQL 时临时改 True
)

SessionLocal = sessionmaker(
    bind=engine,
    autocommit=False,
    autoflush=False,
    expire_on_commit=False,  # commit 后对象属性仍可访问，避免额外查询
)


# ------------------------------------------------------------
# 两种使用方式：FastAPI 用 get_db，其他代码用 get_session
# ------------------------------------------------------------
def get_db() -> Generator[Session, None, None]:
    """
    FastAPI 依赖注入用的会话生成器。
    - 正常结束 commit；异常 rollback；最后 close 归还连接。
    """
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


@contextmanager
def get_session() -> Generator[Session, None, None]:
    """
    非路由代码用的会话上下文管理器。
    - 与 get_db 行为一致，只是使用方式为 `with get_session() as db:`。
    """
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()