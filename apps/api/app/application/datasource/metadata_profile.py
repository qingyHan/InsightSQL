from __future__ import annotations

from collections import Counter
from datetime import UTC, date, datetime
from decimal import Decimal
from statistics import mean
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.application.datasource.service import DatasourceService
from app.infrastructure.db.external_database import ExternalDatabaseService
from app.models.datasource_schemas import (
    ColumnProfileRead,
    DatasourceProfileRead,
    ProfileValueStat,
    TableProfileRead,
)


class MetadataProfileService:
    def __init__(self) -> None:
        self.datasource_service = DatasourceService()
        self.external_db = ExternalDatabaseService()

    def build_profile(
        self,
        db: Session,
        datasource_id: str,
        *,
        sample_limit: int = 200,
    ) -> DatasourceProfileRead:
        datasource = self.datasource_service.get(db, datasource_id)
        snapshot = self.datasource_service.latest_snapshot(db, datasource_id)
        engine = self.external_db.get_engine(datasource)
        generated_at = datetime.now(UTC)
        table_profiles: list[TableProfileRead] = []

        try:
            with engine.connect() as connection:
                preparer = engine.dialect.identifier_preparer
                for table in snapshot.snapshot_json.get("tables", []):
                    table_name = str(table.get("name", ""))
                    if not table_name:
                        continue
                    quoted_table = preparer.quote_identifier(table_name)
                    row_count = int(
                        connection.execute(text(f"SELECT COUNT(*) FROM {quoted_table}")).scalar()
                        or 0
                    )
                    rows = self._load_sample_rows(
                        connection, preparer, table_name, table.get("columns", []), sample_limit
                    )
                    table_profiles.append(
                        self._build_table_profile(
                            table_name, table.get("columns", []), row_count, rows
                        )
                    )
        finally:
            if datasource.db_type == "sqlite":
                engine.dispose()

        return DatasourceProfileRead(
            datasource_id=datasource_id,
            snapshot_version=snapshot.version,
            generated_at=generated_at,
            table_profiles=table_profiles,
        )

    def _load_sample_rows(
        self,
        connection,
        preparer,
        table_name: str,
        columns: list[dict[str, Any]],
        sample_limit: int,
    ) -> list[dict[str, Any]]:
        column_names = [str(column.get("name", "")) for column in columns if column.get("name")]
        if not column_names:
            return []
        quoted_columns = ", ".join(
            preparer.quote_identifier(column_name) for column_name in column_names
        )
        quoted_table = preparer.quote_identifier(table_name)
        query = text(f"SELECT {quoted_columns} FROM {quoted_table} LIMIT {int(sample_limit)}")
        return [dict(row) for row in connection.execute(query).mappings().all()]

    def _build_table_profile(
        self,
        table_name: str,
        columns: list[dict[str, Any]],
        row_count: int,
        rows: list[dict[str, Any]],
    ) -> TableProfileRead:
        column_profiles = [
            self._build_column_profile(table_name, column, rows)
            for column in columns
            if column.get("name")
        ]
        time_columns = [profile for profile in column_profiles if profile.inferred_role == "time"]
        suggested_time_column = time_columns[0].column_name if time_columns else None
        return TableProfileRead(
            table_name=table_name,
            row_count=row_count,
            sampled_row_count=len(rows),
            suggested_time_column=suggested_time_column,
            column_profiles=column_profiles,
        )

    def _build_column_profile(
        self,
        table_name: str,
        column: dict[str, Any],
        rows: list[dict[str, Any]],
    ) -> ColumnProfileRead:
        column_name = str(column.get("name", ""))
        data_type = str(column.get("type", ""))
        raw_values = [row.get(column_name) for row in rows]
        normalized_values = [self._normalize_value(value) for value in raw_values]
        non_null_values = [value for value in normalized_values if value is not None]
        sample_size = len(normalized_values)
        non_null_count = len(non_null_values)
        distinct_values = {self._as_key(value) for value in non_null_values}
        distinct_count = len(distinct_values)
        null_ratio = round((sample_size - non_null_count) / sample_size, 4) if sample_size else 0.0
        distinct_ratio = round(distinct_count / non_null_count, 4) if non_null_count else 0.0
        inferred_role, notes = self._infer_role(
            column_name,
            data_type,
            non_null_values,
            distinct_count=distinct_count,
            distinct_ratio=distinct_ratio,
        )
        sample_values = self._sample_values(non_null_values)
        top_values = self._top_values(non_null_values, sample_size)
        numeric_summary = self._numeric_summary(non_null_values)
        temporal_summary = self._temporal_summary(non_null_values)
        return ColumnProfileRead(
            table_name=table_name,
            column_name=column_name,
            data_type=data_type,
            nullable=bool(column.get("nullable", True)),
            inferred_role=inferred_role,
            sample_size=sample_size,
            non_null_count=non_null_count,
            null_ratio=null_ratio,
            distinct_count=distinct_count,
            distinct_ratio=distinct_ratio,
            sample_values=sample_values,
            top_values=top_values,
            numeric_summary=numeric_summary,
            temporal_summary=temporal_summary,
            notes=notes,
        )

    def _infer_role(
        self,
        column_name: str,
        data_type: str,
        non_null_values: list[Any],
        *,
        distinct_count: int,
        distinct_ratio: float,
    ) -> tuple[str, list[str]]:
        lowered_name = column_name.lower()
        lowered_type = data_type.lower()
        notes: list[str] = []

        if any(
            keyword in lowered_name for keyword in ("date", "time", "day", "created", "updated")
        ) or any(keyword in lowered_type for keyword in ("date", "time")):
            notes.append("字段名或类型命中时间模式")
            return "time", notes

        if lowered_name.endswith("_id") or lowered_name == "id":
            notes.append("字段名呈现标识符模式")
            return "identifier", notes

        numeric_values = [value for value in non_null_values if isinstance(value, (int, float))]
        if numeric_values:
            if any(
                keyword in lowered_name
                for keyword in (
                    "amount",
                    "price",
                    "revenue",
                    "sales",
                    "profit",
                    "cost",
                    "qty",
                    "count",
                    "total",
                    "num",
                )
            ):
                notes.append("数字字段且字段名呈现指标模式")
                return "measure", notes
            if distinct_count <= 20 and distinct_ratio <= 0.35:
                notes.append("数字字段但基数较低，更适合作为离散维度")
                return "dimension", notes
            notes.append("数字字段默认视作指标候选")
            return "measure", notes

        if distinct_count <= 50 and distinct_ratio <= 0.85:
            notes.append("文本字段基数适中，适合作为维度候选")
            return "dimension", notes

        notes.append("缺少足够信号，暂归类为 unknown")
        return "unknown", notes

    def _sample_values(self, values: list[Any], limit: int = 4) -> list[str]:
        ordered: list[str] = []
        seen: set[str] = set()
        for value in values:
            text_value = str(value)
            if text_value in seen:
                continue
            ordered.append(text_value)
            seen.add(text_value)
            if len(ordered) >= limit:
                break
        return ordered

    def _top_values(
        self, values: list[Any], sample_size: int, limit: int = 5
    ) -> list[ProfileValueStat]:
        if not values:
            return []
        counter = Counter(str(value) for value in values)
        return [
            ProfileValueStat(
                value=value,
                count=count,
                ratio=round(count / sample_size, 4) if sample_size else 0.0,
            )
            for value, count in counter.most_common(limit)
        ]

    def _numeric_summary(self, values: list[Any]) -> dict[str, float | None]:
        numeric_values = [float(value) for value in values if isinstance(value, (int, float))]
        if not numeric_values:
            return {}
        return {
            "min": round(min(numeric_values), 4),
            "max": round(max(numeric_values), 4),
            "avg": round(mean(numeric_values), 4),
        }

    def _temporal_summary(self, values: list[Any]) -> dict[str, str | None]:
        temporal_values = [str(value) for value in values if self._looks_like_temporal(value)]
        if not temporal_values:
            return {}
        return {
            "min": min(temporal_values),
            "max": max(temporal_values),
        }

    def _looks_like_temporal(self, value: Any) -> bool:
        if isinstance(value, (datetime, date)):
            return True
        if not isinstance(value, str):
            return False
        try:
            datetime.fromisoformat(value.replace("Z", "+00:00"))
            return True
        except ValueError:
            return False

    def _normalize_value(self, value: Any) -> Any:
        if isinstance(value, Decimal):
            return float(value)
        if isinstance(value, datetime):
            return value.isoformat()
        if isinstance(value, date):
            return value.isoformat()
        return value

    def _as_key(self, value: Any) -> Any:
        if isinstance(value, list):
            return tuple(value)
        if isinstance(value, dict):
            return tuple(sorted(value.items()))
        return value
