import os
from alembic import context
from sqlalchemy import create_engine, pool
from dotenv import load_dotenv

load_dotenv()
options = dict(
    version_table="medcode_alembic_version",
    version_table_schema="public",
    transactional_ddl=True,
)


def migrate():
    with context.begin_transaction():
        context.run_migrations()
        context.execute(
            "REVOKE ALL ON public.medcode_alembic_version FROM PUBLIC, anon, authenticated"
        )


if context.is_offline_mode():
    context.configure(
        url="postgresql://", dialect_opts={"paramstyle": "named"}, **options
    )
    migrate()
else:
    engine = create_engine(
        os.environ["DATABASE_URL"], poolclass=pool.NullPool, hide_parameters=True
    )
    with engine.connect() as connection:
        context.configure(connection=connection, **options)
        migrate()
