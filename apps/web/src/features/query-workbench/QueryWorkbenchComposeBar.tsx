/**
 * 查询工作台输入栏组件
 *
 * 功能：
 * - 数据源选择
 * - 自然语言查询输入
 * - 自动批准/手动审批切换
 * - 支持 Ctrl+Enter 快捷键提交
 */

import { ArrowRightOutlined, DatabaseOutlined, SendOutlined } from "@ant-design/icons";
import { Button, Input, Select, Switch, Tooltip } from "antd";
import { useEffect, useState } from "react";
import { useQuerySessionState } from "../../hooks/useQueryWorkbenchState";
import { useQueryWorkbenchPreferenceState } from "../../hooks/useQueryWorkbenchState";
import { getQuerySuggestions } from "../../services/api";
import type { Datasource, QuerySuggestionItem } from "../../types/api";

const { TextArea } = Input;

interface QueryWorkbenchComposeBarProps {
  canRunQueries: boolean;
  datasources: Datasource[];
  onCreateSession: () => void;
  onNavigate?: (tabKey: string) => void;
}

export function QueryWorkbenchComposeBar({
  canRunQueries,
  datasources,
  onCreateSession,
  onNavigate,
}: QueryWorkbenchComposeBarProps) {
  const { datasourceId, setDatasourceId, question, setQuestion, submitting } = useQuerySessionState();
  const { autoApprove, setAutoApprove } = useQueryWorkbenchPreferenceState();
  const [suggestions, setSuggestions] = useState<QuerySuggestionItem[]>([]);
  const [suggestionLoading, setSuggestionLoading] = useState(false);
  const [suggestionError, setSuggestionError] = useState<string | null>(null);

  const hasDatasources = datasources.length > 0;
  const canSubmit = canRunQueries && hasDatasources && Boolean(question.trim());

  useEffect(() => {
    if (!canRunQueries || !hasDatasources || !datasourceId) {
      setSuggestions([]);
      setSuggestionLoading(false);
      setSuggestionError(null);
      return;
    }

    let cancelled = false;
    const trimmedQuestion = question.trim();
    const timer = window.setTimeout(
      () => {
        setSuggestionLoading(true);
        getQuerySuggestions({
          datasourceId,
          q: trimmedQuestion.length >= 2 ? trimmedQuestion : undefined,
          limit: 6,
        })
          .then((payload) => {
            if (cancelled) return;
            setSuggestions(payload.suggestions ?? []);
            setSuggestionError(null);
          })
          .catch((error: Error) => {
            if (cancelled) return;
            setSuggestions([]);
            setSuggestionError(error.message || "建议加载失败");
          })
          .finally(() => {
            if (!cancelled) setSuggestionLoading(false);
          });
      },
      trimmedQuestion ? 260 : 0,
    );

    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [canRunQueries, datasourceId, hasDatasources, question]);

  /**
   * 处理键盘快捷键
   * Ctrl+Enter 或 Cmd+Enter 提交查询
   */
  function handleKeyDown(e: React.KeyboardEvent<HTMLTextAreaElement>) {
    if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
      e.preventDefault();
      if (canSubmit) onCreateSession();
    }
  }

  return (
    <div className="wb-compose-bar-inner animate-fadeIn" role="search" aria-label="查询输入区">
      {/* 顶部工具行：数据源选择 + 自动批准开关 */}
      <div className="wb-compose-toolbar">
        <div className="wb-compose-source">
          <span className="wb-compose-source-label">
            <DatabaseOutlined /> 数据范围
          </span>
          <Select
            value={datasourceId}
            onChange={setDatasourceId}
            placeholder={hasDatasources ? "选择数据源" : "暂无数据源"}
            disabled={!hasDatasources}
            options={datasources.map((item) => ({ label: item.name, value: item.id }))}
            className="wb-compose-source-select"
            popupMatchSelectWidth={false}
            size="small"
            aria-label="选择数据源"
          />
          {!hasDatasources && (
            <button
              type="button"
              className="wb-compose-goto-ds"
              onClick={() => onNavigate?.("datasource")}
              aria-label="前往初始化数据源"
            >
              前往初始化数据源 <ArrowRightOutlined />
            </button>
          )}
        </div>
        <Tooltip title={autoApprove ? "当前：自动批准执行" : "当前：需手动审批后执行"}>
          <label className="wb-compose-approve-toggle">
            <Switch
              size="small"
              checked={autoApprove}
              onChange={setAutoApprove}
              aria-label={autoApprove ? "自动批准模式已开启" : "手动审批模式已开启"}
            />
            <span>{autoApprove ? "自动批准" : "手动审批"}</span>
          </label>
        </Tooltip>
      </div>

      {/* 底部输入行：自然语言主输入区 + 提交按钮 */}
      <div className="wb-compose-input-row">
        <div className="wb-compose-input">
          <span id="compose-hint" className="wb-sr-only">
            {hasDatasources
              ? "输入问题后可使用 Ctrl+Enter 或点击下方按钮生成 SQL。"
              : "需先连接并选择数据源，才能生成 SQL。"}
          </span>
          <TextArea
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder={
              hasDatasources ? "输入要分析的业务问题" : "请先连接数据源"
            }
            disabled={!canRunQueries || !hasDatasources}
            autoSize={{ minRows: 2, maxRows: 5 }}
            className="wb-compose-textarea wb-focus-glow"
            aria-label="输入自然语言查询问题"
            aria-describedby="compose-hint"
          />
        </div>
        <div className="wb-compose-actions">
          <Tooltip
            title={
              !hasDatasources
                ? "请先选择数据源"
                : !question.trim()
                  ? "请输入查询问题"
                  : !canRunQueries
                    ? "当前角色无查询权限"
                    : ""
            }
          >
            <Button
              type="primary"
              loading={submitting}
              disabled={!canSubmit}
              onClick={onCreateSession}
              className="wb-compose-submit"
              icon={<SendOutlined />}
              aria-label={submitting ? "正在生成 SQL" : "生成 SQL"}
              aria-disabled={!canSubmit}
            >
              {submitting ? "生成中…" : "生成 SQL"}
            </Button>
          </Tooltip>
        </div>
      </div>
      {(suggestions.length > 0 || suggestionLoading || suggestionError) && (
        <div className="wb-query-suggestions" aria-label="查询建议">
          <span className="wb-query-suggestions-label">
            {suggestionLoading ? "建议加载中" : suggestionError ? "建议暂不可用" : "可选建议"}
          </span>
          {suggestionError ? <span className="wb-query-suggestions-error">{suggestionError}</span> : null}
          {suggestions.map((item) => (
            <button
              key={item.id}
              type="button"
              className="wb-query-suggestion-chip"
              title={item.reason}
              onClick={() => setQuestion(item.question)}
            >
              {item.title}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
