import {
  ClockCircleOutlined,
  DeploymentUnitOutlined,
  FieldNumberOutlined,
  SafetyCertificateOutlined,
  TagsOutlined,
} from "@ant-design/icons";
import { Descriptions, Empty, Tag } from "antd";
import { useEffect, useMemo, useState } from "react";

import type { SemanticConfig } from "../../types/api";

interface SemanticStructuredEditorProps {
  config: SemanticConfig;
}

type EntitySelection = { kind: "metric" | "dimension"; name: string };

const BUSINESS_TERM_TYPE_LABELS: Record<string, string> = {
  metric: "指标",
  dimension: "维度",
};

const TIME_RULE_MODE_LABELS: Record<string, string> = {
  previous_month: "上个自然月",
  recent_days: "滚动天数",
  same_period_last_year: "去年同期",
};

export function SemanticStructuredEditor({ config }: SemanticStructuredEditorProps) {
  const firstSelection = useMemo<EntitySelection | null>(() => {
    if (config.metrics[0]) return { kind: "metric", name: config.metrics[0].name };
    if (config.dimensions[0]) return { kind: "dimension", name: config.dimensions[0].name };
    return null;
  }, [config.dimensions, config.metrics]);
  const [selection, setSelection] = useState<EntitySelection | null>(firstSelection);

  useEffect(() => setSelection(firstSelection), [firstSelection]);

  const selectedMetric =
    selection?.kind === "metric" ? config.metrics.find((item) => item.name === selection.name) : undefined;
  const selectedDimension =
    selection?.kind === "dimension" ? config.dimensions.find((item) => item.name === selection.name) : undefined;

  return (
    <div className="semantic-structure">
      <aside className="semantic-entity-tree" aria-label="语义实体">
        <div className="semantic-entity-group">
          <div className="semantic-entity-group-title">
            <FieldNumberOutlined />
            指标 <span>{config.metrics.length}</span>
          </div>
          {config.metrics.map((metric) => (
            <button
              type="button"
              key={metric.name}
              className={selection?.kind === "metric" && selection.name === metric.name ? "is-active" : ""}
              onClick={() => setSelection({ kind: "metric", name: metric.name })}
            >
              <strong>{metric.display_name || metric.name}</strong>
              <small>{metric.source_table}</small>
            </button>
          ))}
        </div>
        <div className="semantic-entity-group">
          <div className="semantic-entity-group-title">
            <DeploymentUnitOutlined />
            维度 <span>{config.dimensions.length}</span>
          </div>
          {config.dimensions.map((dimension) => (
            <button
              type="button"
              key={`${dimension.name}:${dimension.column}`}
              className={selection?.kind === "dimension" && selection.name === dimension.name ? "is-active" : ""}
              onClick={() => setSelection({ kind: "dimension", name: dimension.name })}
            >
              <strong>{dimension.display_name || dimension.name}</strong>
              <small>
                {dimension.source_table}.{dimension.column}
              </small>
            </button>
          ))}
        </div>
      </aside>

      <div className="semantic-entity-detail">
        {!selectedMetric && !selectedDimension ? <Empty description="当前配置还没有指标或维度" /> : null}
        {selectedMetric ? (
          <section>
            <div className="semantic-detail-heading">
              <div>
                <span>指标</span>
                <h2>{selectedMetric.display_name || selectedMetric.name}</h2>
              </div>
              <Tag color="green">{selectedMetric.name}</Tag>
            </div>
            <Descriptions column={1} size="small" bordered>
              <Descriptions.Item label="计算表达式">
                <code>{selectedMetric.expression}</code>
              </Descriptions.Item>
              <Descriptions.Item label="来源表">
                <code>{selectedMetric.source_table}</code>
              </Descriptions.Item>
              <Descriptions.Item label="默认时间列">{selectedMetric.default_time_column || "未设置"}</Descriptions.Item>
              <Descriptions.Item label="同义词">
                {selectedMetric.synonyms.length
                  ? selectedMetric.synonyms.map((item) => <Tag key={item}>{item}</Tag>)
                  : "未设置"}
              </Descriptions.Item>
            </Descriptions>
          </section>
        ) : null}
        {selectedDimension ? (
          <section>
            <div className="semantic-detail-heading">
              <div>
                <span>维度</span>
                <h2>{selectedDimension.display_name || selectedDimension.name}</h2>
              </div>
              <Tag color="blue">{selectedDimension.name}</Tag>
            </div>
            <Descriptions column={1} size="small" bordered>
              <Descriptions.Item label="字段映射">
                <code>
                  {selectedDimension.source_table}.{selectedDimension.column}
                </code>
              </Descriptions.Item>
              <Descriptions.Item label="同义词">
                {selectedDimension.synonyms.length
                  ? selectedDimension.synonyms.map((item) => <Tag key={item}>{item}</Tag>)
                  : "未设置"}
              </Descriptions.Item>
              <Descriptions.Item label="允许下钻">
                {selectedDimension.drilldown_to.length
                  ? selectedDimension.drilldown_to.map((item) => <Tag key={item}>{item}</Tag>)
                  : "无"}
              </Descriptions.Item>
            </Descriptions>
          </section>
        ) : null}

        <div className="semantic-rule-summary">
          <article>
            <TagsOutlined />
            <span>
              <strong>{config.business_terms.length}</strong>业务术语
            </span>
          </article>
          <article>
            <ClockCircleOutlined />
            <span>
              <strong>{config.time_rules.length}</strong>时间规则
            </span>
          </article>
          <article>
            <SafetyCertificateOutlined />
            <span>
              <strong>{config.sensitive_fields.length}</strong>敏感字段
            </span>
          </article>
          <article>
            <DeploymentUnitOutlined />
            <span>
              <strong>{config.drilldown_rules.length}</strong>下钻规则
            </span>
          </article>
        </div>

        <div className="semantic-rule-lists">
          <section>
            <h3>业务术语</h3>
            {config.business_terms.length ? (
              config.business_terms.map((term) => (
                <div key={`${term.term}:${term.target_name}`}>
                  <strong>{term.term}</strong>
                  <span>
                    {BUSINESS_TERM_TYPE_LABELS[term.target_type] ?? term.target_type} · {term.target_name}
                  </span>
                </div>
              ))
            ) : (
              <p>暂无业务术语</p>
            )}
          </section>
          <section>
            <h3>时间规则</h3>
            {config.time_rules.length ? (
              config.time_rules.map((rule) => (
                <div key={`${rule.phrase}:${rule.mode}`}>
                  <strong>{rule.phrase}</strong>
                  <span>
                    {TIME_RULE_MODE_LABELS[rule.mode] ?? rule.mode}
                    {rule.value ? ` · ${rule.value}` : ""}
                  </span>
                </div>
              ))
            ) : (
              <p>暂无时间规则</p>
            )}
          </section>
        </div>
      </div>
    </div>
  );
}
