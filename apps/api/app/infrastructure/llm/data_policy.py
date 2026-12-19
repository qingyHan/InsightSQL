from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any


class LLMDataPolicyService:
    POLICY_VERSION = "llm_minimal_egress_current"
    STAGE_LABELS = {
        "understanding": "问题理解",
        "insight": "结果洞察",
        "sql_generation": "SQL 生成",
    }
    STAGE_ALLOWED_KEYS = {
        "understanding": {
            "semantic_metrics",
            "semantic_dimensions",
            "schema_summary",
            "table_relationship_hints",
            "raw_question",
            "current_date",
            "current_request",
            "heuristic_evidence",
            "clarification_candidates",
            "feedback_signals",
            "allowed_metrics",
            "allowed_dimensions",
            "allowed_tables",
            "few_shot_examples",
        },
        "insight": {
            "structured_request",
            "result_summary",
            "current_report",
            "allowed_evidence_refs",
            "few_shot_examples",
        },
        "sql_generation": {
            "raw_question",
            "structured_request",
            "query_plan",
            "semantic_metrics",
            "semantic_dimensions",
            "schema_summary",
            "allowed_tables",
            "row_limit",
            "complexity",
            "time_column_hint",
        },
    }
    PROHIBITED_KEY_NAMES = {
        "rows",
        "datasets",
        "sample_values",
        "top_values",
        "raw_rows",
        "records",
        "result_rows",
    }
    PROHIBITED_PATH_SUFFIXES = {
        "result_summary.rows",
        "result_summary.datasets",
        "schema_summary.rows",
        "schema_summary.sample_values",
    }

    def evaluate_stage_variables(self, stage: str, variables: dict[str, Any]) -> dict[str, Any]:
        audit = self.audit_stage_variables(stage, variables)
        action = self._derive_policy_action(audit)
        audit["policy_action"] = action
        audit["blocked"] = action == "block"
        audit["warned"] = action == "warn"
        audit["enforced"] = True
        if action == "block":
            audit["notes"] = [
                *audit.get("notes", []),
                "本次调用已被执行层阻断，模型不会接收该 payload。",
            ]
        elif action == "warn":
            audit["notes"] = [
                *audit.get("notes", []),
                "本次调用允许继续，但需要复核额外顶层变量是否合理。",
            ]
        return audit

    def audit_stage_variables(self, stage: str, variables: dict[str, Any]) -> dict[str, Any]:
        observed_keys = sorted(str(key) for key in variables.keys())
        unexpected_keys = sorted(
            key for key in observed_keys if key not in self.STAGE_ALLOWED_KEYS.get(stage, set())
        )
        prohibited_paths = self._find_prohibited_paths(variables)
        contains_schema_summary = "schema_summary" in variables
        contains_result_summary = "result_summary" in variables
        contains_raw_question = "raw_question" in variables
        contains_dataset_rows = any(
            path.endswith("rows") or path.endswith("datasets") for path in prohibited_paths
        )
        contains_sample_values = any(
            path.endswith("sample_values") or path.endswith("top_values")
            for path in prohibited_paths
        )
        violation_count = len(unexpected_keys) + len(prohibited_paths)
        allowed = violation_count == 0

        notes: list[str] = []
        if stage == "understanding":
            notes.append("理解阶段仅允许发送 schema 摘要、语义项、结构化问题与澄清候选。")
        elif stage == "insight":
            notes.append("洞察阶段仅允许发送结果摘要、派生指标与当前结构化报告，不发送原始结果行。")
        elif stage == "sql_generation":
            notes.append(
                "SQL 生成阶段仅允许发送 IR、计划、schema 摘要与表名白名单，不发送结果集样本。"
            )
        if contains_raw_question:
            notes.append("用户自然语言问题可出站，但真实业务数据仍需保留在本地执行。")
        if allowed:
            notes.append("本次出站变量符合最小外发策略。")
        else:
            notes.append("本次出站变量触发策略告警，需要复核是否引入了行级数据或额外上下文。")

        return {
            "policy_version": self.POLICY_VERSION,
            "stage": stage,
            "stage_label": self.STAGE_LABELS.get(stage, stage),
            "allowed": allowed,
            "allowed_top_level_keys": sorted(self.STAGE_ALLOWED_KEYS.get(stage, set())),
            "observed_top_level_keys": observed_keys,
            "unexpected_top_level_keys": unexpected_keys,
            "prohibited_paths": prohibited_paths,
            "contains_schema_summary": contains_schema_summary,
            "contains_result_summary": contains_result_summary,
            "contains_raw_question": contains_raw_question,
            "contains_dataset_rows": contains_dataset_rows,
            "contains_sample_values": contains_sample_values,
            "policy_action": "allow" if allowed else "warn",
            "blocked": False,
            "warned": not allowed,
            "enforced": False,
            "notes": notes,
        }

    def build_access_summary(self, audit_logs: list[Any]) -> dict[str, Any]:
        policy_events: list[dict[str, Any]] = []
        for log in audit_logs:
            detail = getattr(log, "detail_json", None)
            if not isinstance(detail, dict):
                continue
            policy_audit = detail.get("data_policy_audit")
            if isinstance(policy_audit, dict):
                policy_events.append(
                    {
                        "stage": str(policy_audit.get("stage", "")),
                        "allowed": bool(policy_audit.get("allowed", False)),
                        "policy_action": str(
                            policy_audit.get("policy_action")
                            or ("allow" if policy_audit.get("allowed") else "warn")
                        ),
                        "blocked": bool(policy_audit.get("blocked", False)),
                        "warned": bool(policy_audit.get("warned", False)),
                        "unexpected_top_level_keys": list(
                            policy_audit.get("unexpected_top_level_keys", []) or []
                        ),
                        "prohibited_paths": list(policy_audit.get("prohibited_paths", []) or []),
                        "created_at": getattr(log, "created_at", None),
                    }
                )

        stage_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for item in policy_events:
            stage_groups[item["stage"]].append(item)

        stage_profiles: list[dict[str, Any]] = []
        for stage in ("understanding", "insight", "sql_generation"):
            items = stage_groups.get(stage, [])
            last_checked_at = items[0]["created_at"] if items else None
            violations = [item for item in items if not item["allowed"]]
            block_count = sum(
                1 for item in items if item["policy_action"] == "block" or item["blocked"]
            )
            warn_count = sum(
                1 for item in items if item["policy_action"] == "warn" or item["warned"]
            )
            path_counter: Counter[str] = Counter(
                path
                for item in items
                for path in item["prohibited_paths"]
                if isinstance(path, str) and path
            )
            stage_profiles.append(
                {
                    "stage": stage,
                    "label": self.STAGE_LABELS.get(stage, stage),
                    "audited_event_count": len(items),
                    "compliant_event_count": sum(1 for item in items if item["allowed"]),
                    "violation_count": len(violations),
                    "warn_count": warn_count,
                    "block_count": block_count,
                    "last_checked_at": last_checked_at,
                    "top_violation_path": path_counter.most_common(1)[0][0]
                    if path_counter
                    else None,
                    "allowed_payloads": self._build_allowed_payload_labels(stage),
                }
            )

        total_violations = sum(1 for item in policy_events if not item["allowed"])
        warn_event_count = sum(
            1 for item in policy_events if item["policy_action"] == "warn" or item["warned"]
        )
        block_event_count = sum(
            1 for item in policy_events if item["policy_action"] == "block" or item["blocked"]
        )
        violation_timestamps = [
            item["created_at"]
            for item in policy_events
            if not item["allowed"] and item["created_at"]
        ]
        return {
            "policy_version": self.POLICY_VERSION,
            "principles": [
                "真实业务数据在本地数据库执行，不直接发给模型。",
                "理解阶段只发送 Schema 摘要、语义层与结构化请求。",
                "洞察阶段只发送结果摘要、派生指标和警告，不发送原始结果行。",
            ],
            "forbidden_patterns": [
                "原始结果行 rows/datasets",
                "字段采样值 sample_values/top_values",
                "未经摘要化的记录级明细",
            ],
            "summary": {
                "audited_event_count": len(policy_events),
                "compliant_event_count": sum(1 for item in policy_events if item["allowed"]),
                "violation_count": total_violations,
                "warn_event_count": warn_event_count,
                "block_event_count": block_event_count,
                "policy_hit_event_count": warn_event_count + block_event_count,
                "last_checked_at": policy_events[0]["created_at"] if policy_events else None,
                "last_violation_at": max(violation_timestamps) if violation_timestamps else None,
            },
            "stage_profiles": stage_profiles,
        }

    def _derive_policy_action(self, audit: dict[str, Any]) -> str:
        prohibited_paths = audit.get("prohibited_paths", [])
        unexpected_keys = audit.get("unexpected_top_level_keys", [])
        if prohibited_paths:
            return "block"
        if unexpected_keys:
            return "warn"
        return "allow"

    def _find_prohibited_paths(self, payload: Any, *, parent_path: str = "") -> list[str]:
        paths: list[str] = []
        if isinstance(payload, dict):
            for key, value in payload.items():
                key_name = str(key)
                current_path = f"{parent_path}.{key_name}" if parent_path else key_name
                if (
                    key_name in self.PROHIBITED_KEY_NAMES
                    or current_path in self.PROHIBITED_PATH_SUFFIXES
                ):
                    paths.append(current_path)
                paths.extend(self._find_prohibited_paths(value, parent_path=current_path))
        elif isinstance(payload, list):
            for index, item in enumerate(payload[:5]):
                current_path = f"{parent_path}[{index}]"
                paths.extend(self._find_prohibited_paths(item, parent_path=current_path))
        return list(dict.fromkeys(paths))

    def _build_allowed_payload_labels(self, stage: str) -> list[str]:
        if stage == "understanding":
            return [
                "schema_summary",
                "semantic_metrics",
                "semantic_dimensions",
                "current_request",
                "heuristic_evidence",
            ]
        if stage == "insight":
            return ["result_summary", "derived_metrics", "warnings", "current_report"]
        return sorted(self.STAGE_ALLOWED_KEYS.get(stage, set()))
