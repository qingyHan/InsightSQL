import { Button, Collapse, Descriptions, Divider, Drawer, List, Select, Space, Tag, Typography } from "antd";
import { CodeOutlined, DatabaseOutlined } from "@ant-design/icons";
import TextArea from "antd/es/input/TextArea";
import { memo, useEffect, useMemo, useState } from "react";

import { usePersistentState } from "../../hooks/usePersistentState";
import {
  createSemanticBootstrapDraft,
  getDatasourceProfile,
  getSemanticConfig,
  getSemanticSuggestions,
  saveSemanticConfig,
} from "../../services/api";
import type {
  Datasource,
  DatasourceProfile,
  SemanticBootstrap,
  SemanticConfig,
  SemanticSuggestion,
  UserRole,
} from "../../types/api";
import { copyCommand } from "../../utils/clipboard";
import { writeStoredJson } from "../../utils/workspaceState";
import {
  WORKBENCH_STATE_STORAGE_KEY,
  readWorkbenchPersistedStateFromStorage,
  wrapWorkbenchPersistedState,
} from "../../stores/queryWorkbenchStore";
import { showError, showSuccess, showWarning } from "../../utils/errorHandler";
import {
  isSemanticDatasourceCandidate,
  resolvePreferredSemanticDatasource,
} from "../../utils/semanticDatasource";
import { SemanticStructuredEditor } from "./SemanticStructuredEditor";

const emptySemanticConfig: SemanticConfig = {
  metrics: [],
  dimensions: [],
  business_terms: [],
  time_rules: [],
  sensitive_fields: [],
  drilldown_rules: [],
  join_relations: [],
  role_policies: [],
  default_entity_table: null,
};

interface SemanticPanelProps {
  actorRole: UserRole;
  datasources: Datasource[];
  onNavigate?: (tabKey: string) => void;
}

const semanticBootstrapTemplateOptions = [
  { label: "零售", value: "retail" },
  { label: "电商", value: "ecommerce" },
  { label: "SaaS", value: "saas" },
];

function mergeSemanticConfig(base: SemanticConfig, incoming: SemanticConfig): SemanticConfig {
  const merged: SemanticConfig = {
    ...base,
    metrics: [...base.metrics],
    dimensions: [...base.dimensions],
    business_terms: [...base.business_terms],
    time_rules: [...base.time_rules],
    sensitive_fields: [...base.sensitive_fields],
    drilldown_rules: [...base.drilldown_rules],
    role_policies: [...base.role_policies],
    join_relations: [...base.join_relations],
    default_entity_table: base.default_entity_table ?? incoming.default_entity_table ?? null,
  };

  const metricNames = new Set(merged.metrics.map((item) => item.name));
  for (const metric of incoming.metrics) {
    if (!metricNames.has(metric.name)) {
      merged.metrics.push(metric);
      metricNames.add(metric.name);
    }
  }

  const dimensionKeys = new Set(merged.dimensions.map((item) => `${item.name}:${item.source_table}:${item.column}`));
  for (const dimension of incoming.dimensions) {
    const key = `${dimension.name}:${dimension.source_table}:${dimension.column}`;
    if (!dimensionKeys.has(key)) {
      merged.dimensions.push(dimension);
      dimensionKeys.add(key);
    }
  }

  const businessTermKeys = new Set(
    merged.business_terms.map((item) => `${item.term}:${item.target_type}:${item.target_name}`),
  );
  for (const term of incoming.business_terms) {
    const key = `${term.term}:${term.target_type}:${term.target_name}`;
    if (!businessTermKeys.has(key)) {
      merged.business_terms.push(term);
      businessTermKeys.add(key);
    }
  }

  const timeRuleKeys = new Set(merged.time_rules.map((item) => `${item.phrase}:${item.mode}:${item.value ?? ""}`));
  for (const rule of incoming.time_rules) {
    const key = `${rule.phrase}:${rule.mode}:${rule.value ?? ""}`;
    if (!timeRuleKeys.has(key)) {
      merged.time_rules.push(rule);
      timeRuleKeys.add(key);
    }
  }

  const joinRelationKeys = new Set(
    merged.join_relations.map((item) => `${item.from_table}:${item.to_table}:${JSON.stringify(item.on)}`),
  );
  for (const relation of incoming.join_relations) {
    const key = `${relation.from_table}:${relation.to_table}:${JSON.stringify(relation.on)}`;
    if (!joinRelationKeys.has(key)) {
      merged.join_relations.push(relation);
      joinRelationKeys.add(key);
    }
  }

  return merged;
}

type AssistMode = "idle" | "profile" | "suggestions" | "bootstrap";

function SemanticPanelComponent({ actorRole, datasources, onNavigate }: SemanticPanelProps) {
  const [datasourceId, setDatasourceId] = usePersistentState<string | undefined>(
    "insightsql-semantic-datasource",
    undefined,
  );
  const [configText, setConfigText] = useState(JSON.stringify(emptySemanticConfig, null, 2));
  const [jsonEditorOpen, setJsonEditorOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [profile, setProfile] = useState<DatasourceProfile | null>(null);
  const [suggestions, setSuggestions] = useState<SemanticSuggestion | null>(null);
  const [bootstrapResult, setBootstrapResult] = useState<SemanticBootstrap | null>(null);
  const [bootstrapTemplate, setBootstrapTemplate] = usePersistentState<string | undefined>(
    "insightsql-semantic-bootstrap-template",
    undefined,
  );
  const [bootstrapDictionaryText] = usePersistentState<string>("insightsql-semantic-bootstrap-dictionary", "");
  const [profiling, setProfiling] = useState(false);
  const [suggesting, setSuggesting] = useState(false);
  const [bootstrapping, setBootstrapping] = useState(false);
  const [assistMode, setAssistMode] = useState<AssistMode>("idle");
  const canManage = actorRole === "admin";
  const governedDatasources = useMemo(
    () => datasources.filter(isSemanticDatasourceCandidate),
    [datasources],
  );

  useEffect(() => {
    if (datasourceId && !governedDatasources.some((item) => item.id === datasourceId)) {
      setDatasourceId(undefined);
    }
  }, [datasourceId, governedDatasources, setDatasourceId]);

  useEffect(() => {
    if (datasourceId || governedDatasources.length === 0) return;
    let cancelled = false;
    void resolvePreferredSemanticDatasource(governedDatasources).then((preferredId) => {
      if (!cancelled && preferredId) setDatasourceId(preferredId);
    });
    return () => {
      cancelled = true;
    };
  }, [datasourceId, governedDatasources, setDatasourceId]);

  useEffect(() => {
    if (!datasourceId) {
      setConfigText(JSON.stringify(emptySemanticConfig, null, 2));
      setProfile(null);
      setSuggestions(null);
      setBootstrapResult(null);
      return;
    }
    getSemanticConfig(datasourceId)
      .then((response) => {
        setConfigText(JSON.stringify(response.config, null, 2));
      })
      .catch(() => {
        setConfigText(JSON.stringify(emptySemanticConfig, null, 2));
      });
    setProfile(null);
    setSuggestions(null);
    setBootstrapResult(null);
  }, [datasourceId]);

  const datasourceOptions = useMemo(
    () => governedDatasources.map((item) => ({ label: item.name, value: item.id })),
    [governedDatasources],
  );
  const parsedConfig = useMemo(() => {
    try {
      return JSON.parse(configText) as SemanticConfig;
    } catch {
      return null;
    }
  }, [configText]);

  async function handleSave() {
    if (!datasourceId) {
      showWarning("请先选择数据源");
      return;
    }
    setSaving(true);
    try {
      const parsed = JSON.parse(configText) as SemanticConfig;
      await saveSemanticConfig({ datasource_id: datasourceId, config: parsed });
      showSuccess("语义层配置已保存");
    } catch (error) {
      showError(error, "保存失败");
    } finally {
      setSaving(false);
    }
  }

  async function handleProfile() {
    if (!datasourceId) {
      showWarning("请先选择数据源");
      return;
    }
    setProfiling(true);
    try {
      const payload = await getDatasourceProfile(datasourceId);
      setProfile(payload);
      setAssistMode("profile");
      showSuccess("字段画像已生成");
    } catch (error) {
      showError(error, "字段画像生成失败");
    } finally {
      setProfiling(false);
    }
  }

  async function handleSuggestions() {
    if (!datasourceId) {
      showWarning("请先选择数据源");
      return;
    }
    setSuggesting(true);
    try {
      const payload = await getSemanticSuggestions(datasourceId);
      setSuggestions(payload);
      setAssistMode("suggestions");
      showSuccess("语义建议已生成");
    } catch (error) {
      showError(error, "语义建议生成失败");
    } finally {
      setSuggesting(false);
    }
  }

  async function handleBootstrap() {
    if (!datasourceId) {
      showWarning("请先选择数据源");
      return;
    }
    setBootstrapping(true);
    try {
      const payload = await createSemanticBootstrapDraft(datasourceId, {
        industry_template: bootstrapTemplate ?? null,
        dictionary_text: bootstrapDictionaryText.trim() || null,
      });
      setBootstrapResult(payload);
      setConfigText(JSON.stringify(payload.suggested_config, null, 2));
      setAssistMode("bootstrap");
      showSuccess("冷启动草案已生成，请复核后再保存");
    } catch (error) {
      showError(error, "冷启动草案生成失败");
    } finally {
      setBootstrapping(false);
    }
  }

  function handleApplySuggestions() {
    if (!suggestions) return;
    try {
      const currentConfig = JSON.parse(configText) as SemanticConfig;
      const merged = mergeSemanticConfig(currentConfig, suggestions.suggested_config);
      setConfigText(JSON.stringify(merged, null, 2));
      showSuccess("建议已合并到编辑器，请复核后再保存");
    } catch {
      showError("当前编辑器 JSON 格式有误，无法合并建议");
    }
  }

  function handleResetSemanticState() {
    setProfile(null);
    setSuggestions(null);
    setBootstrapResult(null);
    setConfigText(JSON.stringify(emptySemanticConfig, null, 2));
    setAssistMode("idle");
  }

  function handleLaunchStarterQuestion(questionText: string) {
    if (!datasourceId) {
      showWarning("请先选择数据源");
      return;
    }
    const currentState = readWorkbenchPersistedStateFromStorage();
    writeStoredJson(
      WORKBENCH_STATE_STORAGE_KEY,
      wrapWorkbenchPersistedState({
        ...currentState,
        datasourceId,
        question: questionText,
        activeSessionId: undefined,
        workspaceView: "overview",
        leftRailView: "compose",
      }),
    );
    onNavigate?.("workbench");
  }

  const showAssist = assistMode !== "idle";

  return (
    <Space direction="vertical" size={16} style={{ width: "100%" }}>
      {/* ── 工具栏 ── */}
      <div className="semantic-toolbar">
        <Select
          aria-label="选择语义数据源"
          placeholder="选择数据源"
          options={datasourceOptions}
          value={datasourceId}
          onChange={setDatasourceId}
          style={{ width: 240 }}
        />
        <Button onClick={handleProfile} loading={profiling} disabled={!datasourceId}>
          生成画像
        </Button>
        <Button onClick={handleSuggestions} loading={suggesting} disabled={!datasourceId}>
          生成建议
        </Button>
        <Button onClick={handleApplySuggestions} disabled={!suggestions}>
          合并建议
        </Button>
        <div className="semantic-toolbar-spacer" />
        <Button icon={<CodeOutlined />} onClick={() => setJsonEditorOpen(true)} disabled={!datasourceId}>
          高级 JSON
        </Button>
        <Button onClick={handleResetSemanticState} disabled={!datasourceId}>
          清空草稿
        </Button>
        {canManage ? (
          <Button type="primary" onClick={handleSave} loading={saving} disabled={!parsedConfig || !datasourceId}>
            保存语义层
          </Button>
        ) : null}
      </div>

      {!datasourceId ? (
        <section className="semantic-empty-state">
          <span>
            <DatabaseOutlined />
          </span>
          <h2>选择数据源</h2>
          <p>选择连接后管理指标、维度、术语和治理规则。</p>
          {datasources.length === 0 ? (
            <Button type="primary" onClick={() => onNavigate?.("datasource")}>
              添加数据源
            </Button>
          ) : null}
        </section>
      ) : (
        <div className={`semantic-layout${showAssist ? " has-assist" : ""}`}>
          <div className="semantic-primary">
            {parsedConfig && parsedConfig.metrics.length <= 2 ? (
              <div className="semantic-bootstrap-bar">
                <div>
                  <strong>冷启动语义模型</strong>
                  <span>基于行业模板和字段画像生成可复核草案</span>
                </div>
                <Select
                  aria-label="选择行业模板"
                  allowClear
                  placeholder="行业模板"
                  options={semanticBootstrapTemplateOptions}
                  value={bootstrapTemplate}
                  onChange={(value) => setBootstrapTemplate(value)}
                />
                <Button onClick={handleBootstrap} loading={bootstrapping}>
                  生成草案
                </Button>
              </div>
            ) : null}
            {parsedConfig ? (
              <SemanticStructuredEditor config={parsedConfig} />
            ) : (
              <section className="semantic-json-error" role="alert">
                <strong>JSON 格式异常</strong>
                <span>打开高级 JSON 编辑器修复语法后再保存。</span>
                <Button onClick={() => setJsonEditorOpen(true)}>打开编辑器</Button>
              </section>
            )}
          </div>

          {/* 右侧辅助面板 */}
          {showAssist && (
            <div className="semantic-assist">
              {/* 画像面板 */}
              {assistMode === "profile" && profile && (
                <>
                  <div className="semantic-assist-header">
                    <strong>字段画像</strong>
                    <Button size="small" onClick={() => setAssistMode("idle")}>
                      关闭
                    </Button>
                  </div>
                  <Collapse
                    size="small"
                    items={profile.table_profiles.map((table) => ({
                      key: table.table_name,
                      label: `${table.table_name} · ${table.row_count} 行`,
                      children: (
                        <List
                          size="small"
                          dataSource={table.column_profiles}
                          renderItem={(column) => (
                            <List.Item style={{ padding: "6px 0" }}>
                              <Space direction="vertical" size={2} style={{ width: "100%" }}>
                                <Space wrap size={4}>
                                  <Typography.Text strong style={{ fontSize: 12 }}>
                                    {column.column_name}
                                  </Typography.Text>
                                  <Tag style={{ fontSize: 10 }}>{column.data_type}</Tag>
                                  <Tag
                                    color={
                                      column.inferred_role === "measure"
                                        ? "green"
                                        : column.inferred_role === "time"
                                          ? "blue"
                                          : "gold"
                                    }
                                    style={{ fontSize: 10 }}
                                  >
                                    {column.inferred_role}
                                  </Tag>
                                </Space>
                                <Typography.Text type="secondary" style={{ fontSize: 11 }}>
                                  空值率 {column.null_ratio} · 去重率 {column.distinct_ratio}
                                </Typography.Text>
                                {column.sample_values.length > 0 && (
                                  <Typography.Text type="secondary" style={{ fontSize: 11 }}>
                                    样本：{column.sample_values.slice(0, 3).join(" / ")}
                                  </Typography.Text>
                                )}
                              </Space>
                            </List.Item>
                          )}
                        />
                      ),
                    }))}
                  />
                </>
              )}

              {/* 建议面板 */}
              {assistMode === "suggestions" && suggestions && (
                <>
                  <div className="semantic-assist-header">
                    <strong>语义建议</strong>
                    <Button size="small" onClick={() => setAssistMode("idle")}>
                      关闭
                    </Button>
                  </div>
                  <Descriptions size="small" column={1} bordered>
                    <Descriptions.Item label="建议指标">
                      {String(suggestions.metric_suggestions.length)}
                    </Descriptions.Item>
                    <Descriptions.Item label="建议维度">
                      {String(suggestions.dimension_suggestions.length)}
                    </Descriptions.Item>
                    <Descriptions.Item label="主体表">
                      {suggestions.suggested_config.default_entity_table ?? "未识别"}
                    </Descriptions.Item>
                  </Descriptions>
                  {suggestions.notes.length > 0 && (
                    <div className="semantic-assist-notes">{suggestions.notes.join(" ")}</div>
                  )}
                  <Divider orientation="left" style={{ margin: "8px 0", fontSize: 12 }}>
                    指标候选
                  </Divider>
                  <List
                    size="small"
                    locale={{ emptyText: "暂无" }}
                    dataSource={suggestions.metric_suggestions}
                    renderItem={(item) => (
                      <List.Item style={{ padding: "6px 0" }}>
                        <Space direction="vertical" size={2} style={{ width: "100%" }}>
                          <Space wrap size={4}>
                            <Typography.Text strong style={{ fontSize: 12 }}>
                              {item.name}
                            </Typography.Text>
                            <Tag color="green" style={{ fontSize: 10 }}>
                              {item.expression}
                            </Tag>
                            <Tag style={{ fontSize: 10 }}>置信度 {item.confidence}</Tag>
                          </Space>
                          {item.synonyms.length > 0 && (
                            <Typography.Text type="secondary" style={{ fontSize: 11 }}>
                              同义词：{item.synonyms.join("、")}
                            </Typography.Text>
                          )}
                        </Space>
                      </List.Item>
                    )}
                  />
                  <Divider orientation="left" style={{ margin: "8px 0", fontSize: 12 }}>
                    维度候选
                  </Divider>
                  <List
                    size="small"
                    locale={{ emptyText: "暂无" }}
                    dataSource={suggestions.dimension_suggestions}
                    renderItem={(item) => (
                      <List.Item style={{ padding: "6px 0" }}>
                        <Space direction="vertical" size={2} style={{ width: "100%" }}>
                          <Space wrap size={4}>
                            <Typography.Text strong style={{ fontSize: 12 }}>
                              {item.name}
                            </Typography.Text>
                            <Tag color="gold" style={{ fontSize: 10 }}>
                              {item.column}
                            </Tag>
                            <Tag style={{ fontSize: 10 }}>置信度 {item.confidence}</Tag>
                          </Space>
                          {item.synonyms.length > 0 && (
                            <Typography.Text type="secondary" style={{ fontSize: 11 }}>
                              同义词：{item.synonyms.join("、")}
                            </Typography.Text>
                          )}
                        </Space>
                      </List.Item>
                    )}
                  />
                </>
              )}

              {/* 冷启动结果面板 */}
              {assistMode === "bootstrap" && bootstrapResult && (
                <>
                  <div className="semantic-assist-header">
                    <strong>冷启动结果</strong>
                    <Button size="small" onClick={() => setAssistMode("idle")}>
                      关闭
                    </Button>
                  </div>
                  <Descriptions size="small" column={1} bordered>
                    <Descriptions.Item label="模板">
                      {bootstrapResult.industry_template_label ?? "未选择"}
                    </Descriptions.Item>
                    <Descriptions.Item label="指标数">
                      {String(bootstrapResult.readiness_summary.config_metric_count ?? "-")}
                    </Descriptions.Item>
                    <Descriptions.Item label="维度数">
                      {String(bootstrapResult.readiness_summary.config_dimension_count ?? "-")}
                    </Descriptions.Item>
                    <Descriptions.Item label="首轮可用">
                      {bootstrapResult.readiness_summary.ready_for_first_query ? "是" : "否"}
                    </Descriptions.Item>
                  </Descriptions>
                  {bootstrapResult.notes.length > 0 && (
                    <div className="semantic-assist-notes">{bootstrapResult.notes.join(" ")}</div>
                  )}
                  {bootstrapResult.starter_questions.length > 0 && (
                    <>
                      <Divider orientation="left" style={{ margin: "8px 0", fontSize: 12 }}>
                        启动问题
                      </Divider>
                      <List
                        size="small"
                        dataSource={bootstrapResult.starter_questions}
                        renderItem={(question) => (
                          <List.Item
                            actions={[
                              <Button
                                key={`copy-${question}`}
                                size="small"
                                onClick={() => void copyCommand(question, "启动问题")}
                              >
                                复制
                              </Button>,
                              <Button
                                key={`launch-${question}`}
                                type="primary"
                                size="small"
                                onClick={() => handleLaunchStarterQuestion(question)}
                              >
                                去工作台
                              </Button>,
                            ]}
                          >
                            <Typography.Text style={{ fontSize: 12 }}>{question}</Typography.Text>
                          </List.Item>
                        )}
                      />
                    </>
                  )}
                  {bootstrapResult.analysis_templates.length > 0 && (
                    <>
                      <Divider orientation="left" style={{ margin: "8px 0", fontSize: 12 }}>
                        分析模板
                      </Divider>
                      <List
                        size="small"
                        dataSource={bootstrapResult.analysis_templates}
                        renderItem={(item) => (
                          <List.Item style={{ padding: "6px 0" }}>
                            <Space direction="vertical" size={2} style={{ width: "100%" }}>
                              <Typography.Text strong style={{ fontSize: 12 }}>
                                {item.title}
                              </Typography.Text>
                              <Typography.Text style={{ fontSize: 11 }}>{item.question}</Typography.Text>
                              <Typography.Text type="secondary" style={{ fontSize: 11 }}>
                                目标：{item.goal}
                              </Typography.Text>
                            </Space>
                          </List.Item>
                        )}
                      />
                    </>
                  )}
                </>
              )}
            </div>
          )}
        </div>
      )}

      <Drawer
        title="高级 JSON 编辑器"
        width={720}
        open={jsonEditorOpen}
        onClose={() => setJsonEditorOpen(false)}
        extra={parsedConfig ? <Tag color="green">格式有效</Tag> : <Tag color="red">格式错误</Tag>}
      >
        <p className="semantic-json-help">
          高级模式会直接修改完整语义配置。保存前请检查指标表达式、字段映射、权限和敏感字段。
        </p>
        <TextArea
          aria-label="语义配置 JSON"
          rows={32}
          value={configText}
          onChange={(event) => setConfigText(event.target.value)}
          disabled={!canManage}
          className="semantic-editor"
        />
      </Drawer>
    </Space>
  );
}

export const SemanticPanel = memo(SemanticPanelComponent);
