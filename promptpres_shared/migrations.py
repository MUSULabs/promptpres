"""Versioned, additive changes; preserve existing run IDs and result JSON."""
from sqlalchemy import inspect, text


def migrate(engine, schema):
    with engine.begin() as db:
        if db.dialect.name == "sqlite":
            db.exec_driver_sql("BEGIN IMMEDIATE")
        else:
            db.execute(text("SELECT pg_advisory_xact_lock(18307925)"))
        schema.create_all(db)
        db.exec_driver_sql("CREATE TABLE IF NOT EXISTS schema_versions (version INTEGER PRIMARY KEY)")
        for version, step in STEPS:
            if db.exec_driver_sql(f"SELECT version FROM schema_versions WHERE version = {version}").first() is None:
                step(db)
                db.exec_driver_sql(f"INSERT INTO schema_versions (version) VALUES ({version})")


def _columns(db, table: str) -> set[str]:
    return {c["name"] for c in inspect(db).get_columns(table)}


def _v1_owner(db):
    if "owner_id" not in _columns(db, "sessions"):
        db.exec_driver_sql("ALTER TABLE sessions ADD COLUMN owner_id VARCHAR(64)")
    db.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_sessions_owner ON sessions (owner_id)")


def _v2_settings(db):
    if "settings_json" not in _columns(db, "sessions"):
        db.exec_driver_sql("ALTER TABLE sessions ADD COLUMN settings_json TEXT")


def _v3_accounts(db):
    """create_all in migrate() adds users/auth_sessions without changing existing rehearsal ownership."""


def _v4_row_security(db):
    """D-062: PostgreSQL only. Row-level security with no policies closes every table to other roles
    (e.g. a hosted REST API); the owner role the app connects as is not affected. No column changes."""
    if db.dialect.name == "postgresql":
        for table in RLS_TABLES:
            db.exec_driver_sql(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")


def _v5_avatar(db):
    """The picture a person picks for their account: a preset id from api/app/auth.py AVATARS (NULL = initial)."""
    if "avatar" not in _columns(db, "users"):
        db.exec_driver_sql("ALTER TABLE users ADD COLUMN avatar TEXT")


STEPS = ((1, _v1_owner), (2, _v2_settings), (3, _v3_accounts), (4, _v4_row_security), (5, _v5_avatar))
RLS_TABLES = ("users", "auth_sessions", "sessions", "topics_versions", "results", "schema_versions")
