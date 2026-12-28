from sqlalchemy import Engine, inspect, text


RESOURCE_COLUMNS = {
    "feedback_json": "JSON NOT NULL DEFAULT '{}'",
    "usage_status": "VARCHAR(40) NOT NULL DEFAULT 'unread'",
}

IMPORT_TASK_COLUMNS = {
    "extraction_progress": "INTEGER NOT NULL DEFAULT 0",
}


def ensure_runtime_schema(engine: Engine) -> list[str]:
    """Apply additive compatibility patches for databases created by older clients."""
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    applied: list[str] = []
    with engine.begin() as connection:
        patches = {
            "learning_resources": RESOURCE_COLUMNS,
            "import_tasks": IMPORT_TASK_COLUMNS,
        }
        for table_name, columns in patches.items():
            if table_name not in tables:
                continue
            existing = {column["name"] for column in inspector.get_columns(table_name)}
            for name, definition in columns.items():
                if name in existing:
                    continue
                connection.execute(text(f'ALTER TABLE "{table_name}" ADD COLUMN "{name}" {definition}'))
                applied.append(f"{table_name}.{name}")
    return applied
