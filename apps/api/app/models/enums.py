from enum import StrEnum


class DatasourceType(StrEnum):
    MYSQL = "mysql"
    POSTGRESQL = "postgresql"
    SQLITE = "sqlite"


class DatasourceStatus(StrEnum):
    PENDING = "pending"
    ACTIVE = "active"
    FAILED = "failed"
    # 软删除标记：列表默认过滤 ARCHIVED，DELETE 端点写入此状态而非物理删除，
    # 保留行用于审计；如需硬删可由 admin 走单独的回收站端点。
    ARCHIVED = "archived"


class QuerySessionStatus(StrEnum):
    CREATED = "created"
    UNDERSTANDING = "understanding"
    CLARIFY_PENDING = "clarify_pending"
    PLANNED = "planned"
    SQL_DRAFT_READY = "sql_draft_ready"
    APPROVAL_PENDING = "approval_pending"
    EXECUTING = "executing"
    POST_PROCESSING = "post_processing"
    VISUALIZING = "visualizing"
    INSIGHT_GENERATING = "insight_generating"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    # 软删除终态：用户主动归档过期 / 不再需要的会话；列表默认过滤；
    # 物理记录保留供审计与 GDPR 数据访问请求。
    ARCHIVED = "archived"


class ApprovalStatus(StrEnum):
    NOT_REQUIRED = "not_required"
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class IntentType(StrEnum):
    OVERVIEW = "overview"
    COMPARISON = "comparison"
    TREND = "trend"
    RANKING = "ranking"
    ANOMALY = "anomaly"
    REASON = "reason"
    UNKNOWN = "unknown"


class EvidenceLevel(StrEnum):
    A = "A"
    B = "B"
    C = "C"


class ExecutionErrorType(StrEnum):
    SYNTAX_ERROR = "SYNTAX_ERROR"
    OBJECT_NOT_FOUND = "OBJECT_NOT_FOUND"
    PERMISSION_DENIED = "PERMISSION_DENIED"
    TIMEOUT = "TIMEOUT"
    EMPTY_RESULT = "EMPTY_RESULT"
    DEPENDENCY_CONTRACT_DRIFT = "DEPENDENCY_CONTRACT_DRIFT"
    UNREASONABLE_RESULT = "UNREASONABLE_RESULT"
    UNKNOWN = "UNKNOWN"


class MonitorRuleStatus(StrEnum):
    ACTIVE = "active"
    PAUSED = "paused"
    # 软删除标记：列表默认过滤 ARCHIVED，DELETE 端点写入此状态而非物理删除，
    # 保留行用于审计；ACTIVE/PAUSED 之间可通过 PUT 互切（暂停/恢复）。
    ARCHIVED = "archived"


class AlertSeverity(StrEnum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


class UserRole(StrEnum):
    ADMIN = "admin"
    ANALYST = "analyst"
    AUDITOR = "auditor"
    BUSINESS_USER = "business_user"


class AlertStatus(StrEnum):
    OPEN = "open"
    ACKNOWLEDGED = "acknowledged"
    CLOSED = "closed"


class MonitorRunStatus(StrEnum):
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class AuditEntityType(StrEnum):
    DATASOURCE = "datasource"
    SEMANTIC_MODEL = "semantic_model"
    QUERY_SESSION = "query_session"
    QUERY_FEEDBACK = "query_feedback"
    MONITOR_RULE = "monitor_rule"
    MONITOR_RUN = "monitor_run"
    ALERT = "alert"
    SYSTEM_RUNTIME = "system_runtime"


class BackgroundTaskStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class BackgroundTaskType(StrEnum):
    QUERY_EXECUTION = "query_execution"
    MONITOR_RULE_RUN = "monitor_rule_run"
