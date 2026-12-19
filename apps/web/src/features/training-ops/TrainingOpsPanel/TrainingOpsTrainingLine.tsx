import { Card, Collapse, Descriptions, Tag } from "antd";
import type { TrainingOpsSummary } from "../../../types/api";

interface TrainingOpsTrainingLineProps {
  payload: TrainingOpsSummary;
}

function renderReadyTag(value: unknown) {
  return value === true ? <Tag color="green">就绪</Tag> : <Tag color="orange">未就绪</Tag>;
}

function renderStateObservedTag(value: unknown) {
  return value === false ? <Tag color="orange">状态未记录</Tag> : <Tag color="blue">状态已记录</Tag>;
}

function renderEvidenceObservedTag(value: unknown) {
  if (value === true) {
    return <Tag color="green">证据已观察</Tag>;
  }
  if (value === false) {
    return <Tag color="orange">证据未观察</Tag>;
  }
  return <Tag color="default">证据未记录</Tag>;
}

function renderConfirmedTag(value: unknown) {
  return value === true ? <Tag color="green">已确认</Tag> : <Tag color="orange">未确认</Tag>;
}

export function TrainingOpsTrainingLine({ payload }: TrainingOpsTrainingLineProps) {
  const summary = payload.summary;
  const _missingModules = Array.isArray(summary.missing_required_modules)
    ? summary.missing_required_modules.map((item) => String(item))
    : [];

  return (
    <div className="training-asset-workspace">
      <Card title="训练资产概览" className="training-ops-section-card">
        <div className="training-asset-metrics">
          <article>
            <span>可用样本</span>
            <strong>{String(summary.combined_record_count ?? 0)}</strong>
            <small>已合并进入训练资产</small>
          </article>
          <article>
            <span>数据拆分</span>
            <strong>{`${String(summary.train_count ?? 0)} / ${String(summary.valid_count ?? 0)} / ${String(summary.test_count ?? 0)}`}</strong>
            <small>训练 / 验证 / 测试</small>
          </article>
          <article>
            <span>真实会话</span>
            <strong>{String(payload.training_data_summary?.session_record_count ?? 0)}</strong>
            <small>来源可追溯的会话样本</small>
          </article>
          <article>
            <span>最近训练</span>
            <strong>{summary.latest_training_execution_confirmed === true ? "已确认" : "待确认"}</strong>
            <small>{String(summary.latest_training_run_label ?? "尚无运行记录")}</small>
          </article>
        </div>
        <Collapse
          ghost
          size="small"
          className="training-evidence-collapse"
          items={[
            {
              key: "asset-details",
              label: "查看样本构成与训练证据",
              children: (
          <Descriptions bordered size="small" column={2}>
            <Descriptions.Item label="反馈指令样本">
              {String(summary.runtime_feedback_instruction_mix_count ?? 0)}
            </Descriptions.Item>
            <Descriptions.Item label="反馈多轮样本">
              {String(summary.runtime_feedback_chat_mix_count ?? 0)}
            </Descriptions.Item>
            <Descriptions.Item label="反馈监督样本">
              {String(summary.runtime_feedback_supervised_mix_count ?? 0)}
            </Descriptions.Item>
            <Descriptions.Item label="合成 SME 样本">
              {String(payload.training_data_summary?.synthetic_record_count ?? 0)}
            </Descriptions.Item>
            <Descriptions.Item label="真实会话样本">
              {String(payload.training_data_summary?.session_record_count ?? 0)}
            </Descriptions.Item>
            <Descriptions.Item label="企业演示样本">
              {String(payload.training_data_summary?.demo_enterprise_record_count ?? 0)}
            </Descriptions.Item>
            <Descriptions.Item label="蒸馏样本">
              {String(payload.training_data_summary?.distilled_record_count ?? 0)}
            </Descriptions.Item>
            <Descriptions.Item label="适配器精确匹配率">
              {String(summary.adapter_exact_match_rate ?? 0)}
            </Descriptions.Item>
            <Descriptions.Item label="适配器回退样本">
              {String(summary.adapter_fallback_case_count ?? 0)}
            </Descriptions.Item>
            <Descriptions.Item label="训练执行状态">
              {renderStateObservedTag(summary.latest_training_execution_state_observed)}
            </Descriptions.Item>
            <Descriptions.Item label="训练执行证据">
              {renderEvidenceObservedTag(summary.latest_training_execution_evidence_observed)}
            </Descriptions.Item>
            <Descriptions.Item label="训练执行确认">
              {renderConfirmedTag(summary.latest_training_execution_confirmed)}
            </Descriptions.Item>
            <Descriptions.Item label="训练运行标识">
              {String(summary.latest_training_run_label ?? "未记录")}
            </Descriptions.Item>
            <Descriptions.Item label="训练全局步数">
              {String(summary.latest_training_global_step ?? 0)}
            </Descriptions.Item>
          </Descriptions>
              ),
            },
          ]}
        />
      </Card>

      <Card title="训练准入" className="training-ops-section-card training-readiness-card">
        <div className="training-readiness-list">
          <div><span>偏好训练</span>{renderReadyTag(summary.runtime_feedback_ready_for_tuning)}</div>
          <div><span>修订训练</span>{renderReadyTag(summary.runtime_feedback_ready_for_revision_tuning)}</div>
          <div><span>监督混合训练</span>{renderReadyTag(summary.runtime_feedback_ready_for_supervised_mix_tuning)}</div>
        </div>
        <Collapse
          ghost
          size="small"
          className="training-evidence-collapse"
          items={[
            {
              key: "readiness-details",
              label: "查看准入依赖",
              children: (
                <Descriptions bordered size="small" column={2}>
                  <Descriptions.Item label="训练包数量">
                    {renderReadyTag(summary.runtime_feedback_training_pack_ready_for_tuning)}
                  </Descriptions.Item>
                  <Descriptions.Item label="提供方组合">
                    {renderReadyTag(summary.runtime_feedback_provider_mix_ready)}
                  </Descriptions.Item>
                  <Descriptions.Item label="运营闭环">
                    {renderReadyTag(summary.runtime_feedback_ready_for_operational_tuning)}
                  </Descriptions.Item>
                </Descriptions>
              ),
            },
          ]}
        />
      </Card>
    </div>
  );
}
