from __future__ import annotations

from typing import Any

from sqlalchemy import text

from app.infrastructure.db.external_database import ExternalDatabaseService
from app.models.db import DatasourceModel


class SQLTablePresenceProbe:
    """Infrastructure adapter for lightweight table row-existence checks."""

    def __init__(self, external_db: ExternalDatabaseService | None = None) -> None:
        self.external_db = external_db or ExternalDatabaseService()

    def table_has_rows(self, datasource: DatasourceModel, table_name: str) -> bool:
        engine = self.external_db.get_engine(datasource)
        try:
            with engine.connect() as connection:
                quoted_table = self._quote_table_name(connection, table_name)
                result = connection.execute(text(f"SELECT 1 FROM {quoted_table} LIMIT 1"))
                return result.first() is not None
        except Exception:
            return False
        finally:
            if datasource.db_type == "sqlite":
                engine.dispose()

    @staticmethod
    def _quote_table_name(connection: Any, table_name: str) -> str:
        preparer = connection.dialect.identifier_preparer
        return ".".join(preparer.quote_identifier(part) for part in table_name.split(".") if part)
