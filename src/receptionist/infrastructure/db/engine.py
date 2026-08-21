from urllib.parse import quote, urlsplit, urlunsplit

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from receptionist.config import get_settings

settings = get_settings()

engine = create_async_engine(
    settings.database_url,
    pool_size=5,
    max_overflow=5,
    pool_pre_ping=True
)

async_session_factory = async_sessionmaker(engine, expire_on_commit=False)


def derive_rls_url(database_url: str, password: str) -> str:
    parts = urlsplit(database_url)
    host = parts.hostname or "localhost"
    netloc = f"app_user:{quote(password, safe='')}@{host}"
    if parts.port:
        netloc += f":{parts.port}"
    return urlunsplit((parts.scheme, netloc, parts.path, "", ""))


rls_database_url = settings.database_rls_url or derive_rls_url(
    settings.database_url, settings.app_user_password.get_secret_value()
)

rls_engine = create_async_engine(
    rls_database_url,
    pool_size=5,
    max_overflow=5,
    pool_pre_ping=True,
)

rls_async_session_factory = async_sessionmaker(rls_engine, expire_on_commit=False)
