from logging.config import fileConfig

from sqlalchemy import engine_from_config, pool
from sqlalchemy.schema import SchemaItem

from alembic import context
from app.core.settings import settings
from app.db import monitoring  # noqa: F401
from app.db.models import Base

config = context.config
if config.config_file_name is not None:
    try:
        fileConfig(config.config_file_name)
    except KeyError:
        pass
config.set_main_option("sqlalchemy.url", settings.database_url)
target_metadata = Base.metadata


def include_object(
    obj: SchemaItem, name: str | None, type_: str, reflected: bool, compare_to: SchemaItem | None
) -> bool:
    # Native PostGIS columns are generated/indexed only in PostgreSQL by migration 0010.
    if not reflected or compare_to is not None:
        return True
    if type_ == "table" and name == "spatial_ref_sys":
        return False
    family = {
        "monitoring_zones": {"geometry_wgs84", "ix_monitoring_zones_geometry_wgs84"},
        "monitoring_processed_events": {
            "geography_wgs84",
            "ix_monitoring_processed_geography_wgs84",
        },
    }
    table = getattr(getattr(obj, "table", None), "name", "")
    return name not in family.get(table, set())


def run_migrations_offline() -> None:
    context.configure(
        url=settings.database_url, target_metadata=target_metadata, literal_binds=True
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    configuration = config.get_section(config.config_ini_section, {})
    configuration["sqlalchemy.url"] = settings.database_url
    connectable = engine_from_config(configuration, prefix="sqlalchemy.", poolclass=pool.NullPool)
    with connectable.connect() as connection:
        context.configure(
            connection=connection, target_metadata=target_metadata, include_object=include_object
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
