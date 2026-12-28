from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, inspect


def upgrade_database(engine: Engine) -> str:
    """Attach legacy databases to Alembic and apply all future migrations."""
    backend_root = Path(__file__).resolve().parents[2]
    config = Config(str(backend_root / "alembic.ini"))
    config.set_main_option("script_location", str(backend_root / "migrations").replace("%", "%%"))
    tables = set(inspect(engine).get_table_names())
    if "alembic_version" not in tables:
        # Existing clients were created from current SQLAlchemy metadata plus
        # additive compatibility patches. Mark that state as the baseline so
        # historical CREATE TABLE revisions are not replayed over user data.
        command.stamp(config, "head")
        return "stamped"
    command.upgrade(config, "head")
    return "upgraded"
