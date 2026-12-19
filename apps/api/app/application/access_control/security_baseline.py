from __future__ import annotations

from typing import Any

from app.application.datasource.policy import requires_semantic_governance
from app.core.config import DEFAULT_APP_SECRET_KEY, get_settings
from app.models.db import DatasourceModel
from app.models.semantic_schemas import (
    SemanticConfig,
)


class SecurityBaselineService:
    def __init__(self) -> None:
        self.settings = get_settings()

    def build(
        self,
        *,
        datasources: list[DatasourceModel],
        access_audit_log_count: int,
        llm_policy_summary: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        llm_policy_summary = llm_policy_summary or {}
        datasource_summary = self._summarize_datasources(datasources)
        llm_audited_event_count = int(llm_policy_summary.get("audited_event_count", 0) or 0)
        llm_policy_violation_count = int(llm_policy_summary.get("violation_count", 0) or 0)

        deployment_modes = self._build_deployment_modes()
        checks = [
            self._build_secret_key_check(),
            self._build_identity_boundary_check(),
            self._build_readonly_check(datasource_summary),
            self._build_sensitive_policy_check(datasource_summary),
            self._build_llm_egress_check(llm_audited_event_count, llm_policy_violation_count),
            self._build_row_limit_check(),
            self._build_audit_trace_check(access_audit_log_count, llm_audited_event_count),
            self._build_private_deployment_check(deployment_modes),
        ]

        ready_check_count = sum(1 for item in checks if item["status"] == "ready")
        attention_check_count = sum(1 for item in checks if item["status"] == "attention")
        review_check_count = sum(1 for item in checks if item["status"] == "review")
        ready = attention_check_count == 0

        return {
            "summary": {
                "ready": ready,
                "check_count": len(checks),
                "ready_check_count": ready_check_count,
                "review_check_count": review_check_count,
                "attention_check_count": attention_check_count,
                "active_datasource_count": datasource_summary["active_datasource_count"],
                "non_sqlite_active_datasource_count": datasource_summary[
                    "non_sqlite_active_datasource_count"
                ],
                "readonly_candidate_count": datasource_summary["readonly_candidate_count"],
                "readonly_gap_count": datasource_summary["readonly_gap_count"],
                "sensitive_policy_gap_count": datasource_summary["sensitive_policy_gap_count"],
                "llm_policy_audited_event_count": llm_audited_event_count,
                "llm_policy_violation_count": llm_policy_violation_count,
                "access_audit_log_count": access_audit_log_count,
                "uses_default_secret_key": self.settings.app_secret_key == DEFAULT_APP_SECRET_KEY,
                "auth_mode": self.settings.effective_auth_mode(),
                "client_header_auth_enabled": self.settings.trust_client_user_headers_enabled(),
                "demo_session_available": self.settings.allow_default_actor_fallback_enabled(),
                "proxy_auth_secret_configured": bool(self.settings.trusted_proxy_auth_secret),
                "row_limit": self.settings.max_rows,
                "private_deployment_mode_count": len(
                    self._available_private_deployment_modes(deployment_modes)
                ),
            },
            "checks": checks,
            "deployment_modes": deployment_modes,
            "notes": [
                "真实业务数据默认保留在本地数据库执行，模型仅接触必要结构信息和摘要。",
                "安全基线偏向交付前自查，并不替代更细粒度的数据库权限审计。",
            ],
        }

    def _build_secret_key_check(self) -> dict[str, Any]:
        if self.settings.app_secret_key == DEFAULT_APP_SECRET_KEY:
            return {
                "key": "runtime_secret_key",
                "label": "运行时签名密钥",
                "status": "attention" if self.settings.app_env == "production" else "review",
                "detail": "当前仍使用默认 app_secret_key，数据源密码加密和会话签名都还不具备生产级强度。",
            }
        return {
            "key": "runtime_secret_key",
            "label": "运行时签名密钥",
            "status": "ready",
            "detail": "当前 app_secret_key 已替换为非默认值，可支撑数据源密钥加密和签名会话校验。",
        }

    def _build_identity_boundary_check(self) -> dict[str, Any]:
        effective_auth_mode = self.settings.effective_auth_mode()
        if effective_auth_mode == "proxy":
            if not self.settings.trusted_proxy_auth_secret:
                return {
                    "key": "identity_trust_boundary",
                    "label": "身份信任边界",
                    "status": "attention",
                    "detail": "当前认证模式为 proxy，但还没有配置受信代理共享密钥，后端无法确认身份头确实来自代理。",
                }
            return {
                "key": "identity_trust_boundary",
                "label": "身份信任边界",
                "status": "ready",
                "detail": "当前认证模式为 proxy，请求身份由受信代理注入并经过共享密钥校验，符合正式交付所需的服务端身份边界。",
            }
        if self.settings.trust_client_user_headers_enabled():
            is_development = self.settings.app_env != "production"
            return {
                "key": "identity_trust_boundary",
                "label": "身份信任边界",
                "status": "review" if is_development else "attention",
                "detail": (
                    f"当前为开发环境，认证模式为 {effective_auth_mode}，允许联调身份头；正式部署时启动校验会强制要求受信代理和共享密钥。"
                    if is_development
                    else f"当前认证模式为 {effective_auth_mode}，仍允许请求头注入身份，需要在交付前收紧到受信代理边界。"
                ),
            }
        if self.settings.allow_default_actor_fallback_enabled():
            return {
                "key": "identity_trust_boundary",
                "label": "身份信任边界",
                "status": "attention",
                "detail": f"当前认证模式为 {effective_auth_mode}，仍开放演示会话或默认身份回退，适合试点演示，不满足正式交付所需的认证边界。",
            }
        return {
            "key": "identity_trust_boundary",
            "label": "身份信任边界",
            "status": "ready",
            "detail": "当前已关闭客户端直传身份和默认演示回退，系统要求接入受信认证代理或服务端签名会话。",
        }

    def _summarize_datasources(self, datasources: list[DatasourceModel]) -> dict[str, int]:
        active_datasources = [
            item for item in datasources if getattr(item, "status", "") == "active"
        ]
        semantic_governance_datasources = [
            item for item in active_datasources if requires_semantic_governance(item)
        ]
        non_sqlite_active_datasources = [
            item for item in active_datasources if getattr(item, "db_type", "") != "sqlite"
        ]
        readonly_candidate_count = 0
        sensitive_policy_gap_count = 0

        for datasource in non_sqlite_active_datasources:
            if self._is_readonly_like(
                getattr(datasource, "username", None), getattr(datasource, "options_json", {}) or {}
            ):
                readonly_candidate_count += 1

        for datasource in semantic_governance_datasources:
            semantic = self._coerce_semantic_config(datasource)
            if semantic is not None and not semantic.sensitive_fields:
                sensitive_policy_gap_count += 1

        return {
            "active_datasource_count": len(active_datasources),
            "semantic_governance_datasource_count": len(semantic_governance_datasources),
            "non_sqlite_active_datasource_count": len(non_sqlite_active_datasources),
            "readonly_candidate_count": readonly_candidate_count,
            "readonly_gap_count": len(non_sqlite_active_datasources) - readonly_candidate_count,
            "sensitive_policy_gap_count": sensitive_policy_gap_count,
        }

    def _coerce_semantic_config(self, datasource: DatasourceModel) -> SemanticConfig | None:
        semantic_model = getattr(datasource, "semantic_model", None)
        if semantic_model is None or not isinstance(
            getattr(semantic_model, "config_json", None), dict
        ):
            return None
        return SemanticConfig.model_validate(semantic_model.config_json)

    def _is_readonly_like(self, username: str | None, options: dict[str, Any]) -> bool:
        if bool(options.get("read_only")):
            return True
        if not isinstance(username, str) or not username.strip():
            return False
        normalized = username.strip().lower()
        return (
            "readonly" in normalized
            or normalized.startswith("ro_")
            or normalized.startswith("read_")
            or normalized.endswith("_ro")
            or normalized == self.settings.demo_mysql_readonly_user.lower()
        )

    def _build_readonly_check(self, datasource_summary: dict[str, int]) -> dict[str, Any]:
        active_count = datasource_summary["non_sqlite_active_datasource_count"]
        readonly_candidate_count = datasource_summary["readonly_candidate_count"]
        if active_count == 0:
            return {
                "key": "readonly_datasource_credentials",
                "label": "只读账号基线",
                "status": "review",
                "detail": "当前没有 active 的非 SQLite 数据源，暂时无法从连接账号上验证只读权限基线。",
            }
        if readonly_candidate_count == active_count:
            return {
                "key": "readonly_datasource_credentials",
                "label": "只读账号基线",
                "status": "ready",
                "detail": f"当前 {readonly_candidate_count} 个 active 非 SQLite 数据源都具备明显的只读账号信号或显式 read_only 标记。",
            }
        return {
            "key": "readonly_datasource_credentials",
            "label": "只读账号基线",
            "status": "attention",
            "detail": f"当前仅 {readonly_candidate_count} / {active_count} 个 active 非 SQLite 数据源具备只读账号信号，建议优先复核数据库账号权限。",
        }

    def _build_sensitive_policy_check(self, datasource_summary: dict[str, int]) -> dict[str, Any]:
        active_count = datasource_summary["semantic_governance_datasource_count"]
        gap_count = datasource_summary["sensitive_policy_gap_count"]
        if active_count == 0:
            return {
                "key": "sensitive_field_governance",
                "label": "敏感字段治理",
                "status": "review",
                "detail": "当前还没有问数数据源进入语义安全基线检查，敏感字段策略将在接入后继续校验。",
            }
        if gap_count == 0:
            return {
                "key": "sensitive_field_governance",
                "label": "敏感字段治理",
                "status": "ready",
                "detail": "当前问数数据源的语义层都已声明敏感字段策略，可支撑脱敏与拒绝访问。",
            }
        return {
            "key": "sensitive_field_governance",
            "label": "敏感字段治理",
            "status": "attention",
            "detail": f"当前仍有 {gap_count} 个问数数据源未声明敏感字段策略，交付前应补齐脱敏基线。",
        }

    def _build_llm_egress_check(
        self, audited_event_count: int, violation_count: int
    ) -> dict[str, Any]:
        if violation_count > 0:
            return {
                "key": "llm_data_egress_policy",
                "label": "LLM 数据最小外发",
                "status": "attention",
                "detail": f"最近已审计 {audited_event_count} 次理解/洞察调用，但仍发现 {violation_count} 次策略告警，需优先复核 payload。",
            }
        if audited_event_count == 0:
            return {
                "key": "llm_data_egress_policy",
                "label": "LLM 数据最小外发",
                "status": "review",
                "detail": "策略已固化，但当前还没有新的理解/洞察审计记录，建议至少跑一轮主链生成证据。",
            }
        return {
            "key": "llm_data_egress_policy",
            "label": "LLM 数据最小外发",
            "status": "ready",
            "detail": f"最近已审计 {audited_event_count} 次理解/洞察调用，当前未发现行级结果或采样值外发告警。",
        }

    def _build_row_limit_check(self) -> dict[str, Any]:
        if self.settings.max_rows <= 0:
            return {
                "key": "result_row_limit",
                "label": "结果行数限制",
                "status": "attention",
                "detail": "当前未配置有效的结果行数限制，可能放大明细结果暴露风险。",
            }
        if self.settings.max_rows > 1000:
            return {
                "key": "result_row_limit",
                "label": "结果行数限制",
                "status": "review",
                "detail": f"当前结果行数上限为 {self.settings.max_rows}，已具备限制但仍建议按交付场景继续收紧。",
            }
        return {
            "key": "result_row_limit",
            "label": "结果行数限制",
            "status": "ready",
            "detail": f"当前结果行数上限为 {self.settings.max_rows}，符合默认交付基线。",
        }

    def _build_audit_trace_check(
        self, access_audit_log_count: int, llm_audited_event_count: int
    ) -> dict[str, Any]:
        if access_audit_log_count > 0 and llm_audited_event_count > 0:
            return {
                "key": "audit_trace_coverage",
                "label": "审计留痕覆盖",
                "status": "ready",
                "detail": f"当前已有 {access_audit_log_count} 条权限治理审计记录和 {llm_audited_event_count} 条 LLM 出站审计记录。",
            }
        if access_audit_log_count > 0 or llm_audited_event_count > 0:
            return {
                "key": "audit_trace_coverage",
                "label": "审计留痕覆盖",
                "status": "review",
                "detail": "当前已有部分治理或模型审计记录，但还没有形成完整的安全留痕覆盖。",
            }
        return {
            "key": "audit_trace_coverage",
            "label": "审计留痕覆盖",
            "status": "attention",
            "detail": "当前既没有权限治理审计，也没有 LLM 出站审计，交付前至少应补一轮主链留痕。",
        }

    def _build_private_deployment_check(
        self, deployment_modes: list[dict[str, Any]]
    ) -> dict[str, Any]:
        available_private_modes = self._available_private_deployment_modes(deployment_modes)
        if available_private_modes:
            labels = " / ".join(item["label"] for item in available_private_modes)
            return {
                "key": "private_deployment_path",
                "label": "私有化部署预案",
                "status": "ready",
                "detail": f"当前已配置 {labels}，可以在数据安全要求更高的场景下优先使用私有推理链路。",
            }
        return {
            "key": "private_deployment_path",
            "label": "私有化部署预案",
            "status": "review",
            "detail": "当前仍可采用公有 API + 本地执行，但尚未配置可直接切换的私有推理链路。",
        }

    def _available_private_deployment_modes(
        self, deployment_modes: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        return [
            item
            for item in deployment_modes
            if item["key"] in {"remote_api_inference", "local_private_inference"}
            and item["available"]
        ]

    def _build_deployment_modes(self) -> list[dict[str, Any]]:
        local_ready = bool(self.settings.local_llm_base_url and self.settings.local_llm_model)
        remote_api_ready = self.settings.remote_api_configured()
        backend_mode = self.settings.normalized_llm_backend()
        return [
            {
                "key": "public_api_local_execution",
                "label": "公有 API + 本地执行",
                "available": remote_api_ready or backend_mode == "heuristic",
                "recommended": not local_ready and not remote_api_ready,
                "detail": "业务 SQL 与数据查询仍在本地数据库执行，模型仅接触 schema 摘要、口径和结果摘要。",
            },
            {
                "key": "remote_api_inference",
                "label": "统一远程 API 推理",
                "available": remote_api_ready,
                "recommended": remote_api_ready,
                "detail": "适合企业已有 OpenAI-compatible 私有推理服务、代理层或外部 API 时接入，统一按远程 API 接口接入。",
            },
            {
                "key": "local_private_inference",
                "label": "纯本地模型",
                "available": local_ready,
                "recommended": local_ready and backend_mode in {"local", "local_api"},
                "detail": "适合对数据外发更敏感的场景，理解和洞察都可优先走本地模型链路。",
            },
        ]
