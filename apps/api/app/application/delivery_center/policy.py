from __future__ import annotations

from app.application.governance_labels import FULL_VERIFY_STEP_LABELS
from app.models.enums import UserRole

CHECK_LABELS: dict[str, str] = dict(FULL_VERIFY_STEP_LABELS)

SUMMARY_DRIFT_LABELS: dict[str, str] = {
    "runtime_feedback_record_count": "反馈记录",
    "runtime_feedback_preference_count": "偏好样本",
    "runtime_feedback_revision_count": "修订反馈样本",
    "runtime_feedback_supervised_mix_count": "监督微调混合样本",
    "adapter_fallback_case_count": "适配器回退案例",
    "combined_train_count": "合并训练样本",
}

ROLE_LABELS: dict[str, str] = {
    UserRole.ADMIN.value: "管理员",
    UserRole.ANALYST.value: "分析师",
    UserRole.AUDITOR.value: "审计员",
    UserRole.BUSINESS_USER.value: "业务用户",
}
