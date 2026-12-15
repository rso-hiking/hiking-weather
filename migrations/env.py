"""Alembic environment: how `alembic upgrade` / `alembic revision` connect to the database.

Changed from the generated template:
- the database URL comes from app.config.Settings (env var DATABASE_URL or .env), not from
  alembic.ini, so the database is configured in exactly one place;
- target_metadata points at our models, which enables `--autogenerate`;
- autogenerate only looks at tables defined in our models (include_name), so it never
  proposes to drop tables it doesn't own.
"""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool

from app.adapters.db.models import Base
from app.config import Settings

# The Alembic Config object: gives access to the values in alembic.ini.
config = context.config

# Set up Python logging as described in alembic.ini.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# The tables our code expects; autogenerate compares them with the real database.
target_metadata = Base.metadata


def include_name(name, type_, parent_names) -> bool:
    """Called by autogenerate for every name it finds in the database before reflecting it."""
    if type_ == "table":
        return name in target_metadata.tables
    return True


CONFIGURE_OPTIONS = {
    "target_metadata": target_metadata,
    "include_name": include_name,
}


def get_database_url() -> str:
    url = Settings().database_url
    if not url:
        raise RuntimeError("DATABASE_URL is not set (see .env.example)")
    return url


def run_migrations_offline() -> None:
    """'Offline' mode (`alembic upgrade head --sql`): print the SQL instead of running it."""
    context.configure(
        url=get_database_url(),
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        **CONFIGURE_OPTIONS,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """'Online' mode: connect to the database and run the migrations in a transaction."""
    # NullPool: a one-off command doesn't need a connection pool.
    engine = create_engine(get_database_url(), poolclass=pool.NullPool)

    with engine.connect() as connection:
        context.configure(connection=connection, **CONFIGURE_OPTIONS)

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
