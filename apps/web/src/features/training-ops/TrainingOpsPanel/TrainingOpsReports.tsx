import { DownloadOutlined } from "@ant-design/icons";
import { Button, Card, Collapse, Dropdown, List, Space, Tag, Tooltip, Typography } from "antd";
import { memo } from "react";

import {
  downloadTrainingOpsArchiveManifestJson,
  downloadTrainingOpsBriefingMarkdown,
  downloadTrainingOpsHandoffJson,
  downloadTrainingOpsHandoffMarkdown,
  downloadTrainingOpsReport,
  downloadTrainingOpsReportsArchive,
  downloadTrainingOpsShareMarkdown,
} from "../../../services/api";
import type { TrainingOpsSummary } from "../../../types/api";
import { createExportActions } from "../../../utils/createExportActions";
import { downloadBlobAsset } from "../../../utils/downloads";
import { PanelState } from "../../../components/PanelState";
import { WorkspaceExportActions } from "../../../components/WorkspaceExportActions";

interface TrainingOpsReportsProps {
  payload: TrainingOpsSummary;
}

function TrainingOpsReportsComponent({ payload }: TrainingOpsReportsProps) {
  const reports = payload.reports ?? {};
  const guidance = payload.guidance ?? {};
  const blockers = Array.isArray(guidance.blockers) ? guidance.blockers.map((item) => String(item)) : [];

  const severity = String(guidance.severity ?? "low");
  const reportEntries = Object.entries(reports as Record<string, unknown>).filter(
    ([, value]) => typeof value === "object" && value !== null,
  );
  const priorityReportLabels = ["发布评分卡", "训练就绪报告", "训练执行报告", "运行反馈看板"];
  const prioritizedReports = [...reportEntries].sort(([, leftValue], [, rightValue]) => {
    const leftIndex = priorityReportLabels.indexOf(String((leftValue as Record<string, unknown>).label ?? ""));
    const rightIndex = priorityReportLabels.indexOf(String((rightValue as Record<string, unknown>).label ?? ""));
    return (leftIndex < 0 ? priorityReportLabels.length : leftIndex) -
      (rightIndex < 0 ? priorityReportLabels.length : rightIndex);
  });
  const primaryReports = prioritizedReports.slice(0, 4);
  const supportingReports = prioritizedReports.slice(4);

  const reportExportActions = createExportActions([
    {
      key: "archive",
      label: "导出完整归档 ZIP",
      download: downloadTrainingOpsReportsArchive,
      filename: "training-ops-reports-latest.zip",
      successLabel: "训练运营报告归档",
      primary: true,
    },
    {
      key: "share",
      label: "导出分享摘要 MD",
      download: downloadTrainingOpsShareMarkdown,
      filename: "training-ops-share-latest.md",
      successLabel: "训练运营分享摘要",
    },
    {
      key: "manifest",
      label: "导出归档清单 JSON",
      download: downloadTrainingOpsArchiveManifestJson,
      filename: "training-ops-archive-manifest-latest.json",
      successLabel: "训练运营归档清单",
    },
    {
      key: "briefing",
      label: "导出运营简报 MD",
      download: downloadTrainingOpsBriefingMarkdown,
      filename: "training-ops-briefing-latest.md",
      successLabel: "训练运营简报",
    },
    {
      key: "handoff-md",
      label: "导出交接单 MD",
      download: downloadTrainingOpsHandoffMarkdown,
      filename: "training-ops-handoff-latest.md",
      successLabel: "训练运营交接单 MD",
    },
    {
      key: "handoff-json",
      label: "导出交接 JSON",
      download: downloadTrainingOpsHandoffJson,
      filename: "training-ops-handoff-latest.json",
      successLabel: "训练运营交接 JSON",
    },
  ]);

  async function handleDownloadReport(path: string, filename: string, label: string) {
    await downloadBlobAsset(() => downloadTrainingOpsReport(path), {
      filename,
      successMessage: `${label} 已导出`,
      failureMessage: `${label} 导出失败`,
    });
  }

  function renderReportEntry([, value]: [string, unknown]) {
    const report = value as Record<string, unknown>;
    const label = String(report.label ?? "报告");
    const filename = String(report.filename ?? "report.json");
    const markdownFilename = typeof report.markdown_filename === "string" ? report.markdown_filename : null;
    const downloadPath = typeof report.download_path === "string" ? report.download_path : null;
    const markdownPath = typeof report.markdown_download_path === "string" ? report.markdown_download_path : null;
    const exists = report.exists === true;
    const formatItems = [
      downloadPath
        ? {
            key: "json",
            label: "导出 JSON",
            onClick: () => void handleDownloadReport(downloadPath, filename, label),
          }
        : null,
      markdownPath && markdownFilename
        ? {
            key: "markdown",
            label: "导出 Markdown",
            onClick: () => void handleDownloadReport(markdownPath, markdownFilename, `${label} Markdown`),
          }
        : null,
    ].filter((item): item is NonNullable<typeof item> => item !== null);
    return (
      <List.Item
        actions={[
          <Tag key={`${label}-status`} color={exists ? "green" : "default"}>
            {exists ? "已生成" : "缺失"}
          </Tag>,
          formatItems.length ? (
            <Dropdown key={`${label}-formats`} menu={{ items: formatItems }} trigger={["click"]}>
              <Tooltip title={`导出${label}`}>
                <Button size="small" icon={<DownloadOutlined />} aria-label={`导出${label}`} />
              </Tooltip>
            </Dropdown>
          ) : null,
        ].filter(Boolean)}
      >
        <List.Item.Meta title={label} description={filename} />
      </List.Item>
    );
  }

  return (
    <Card title="报告与导出" className="ops-section-card">
      <Space direction="vertical" size={16} style={{ width: "100%" }}>
        {blockers.length > 0 ? (
          <section className="training-report-blockers">
            <strong>交付前需处理</strong>
            {blockers.map((item) => (
              <Typography.Text key={item} type={severity === "low" ? "secondary" : "warning"}>
                {item}
              </Typography.Text>
            ))}
          </section>
        ) : null}

        {reportEntries.length > 0 ? (
          <section className="training-report-section">
            <div className="training-report-heading">
              <strong>关键报告</strong>
              <WorkspaceExportActions actions={reportExportActions} />
            </div>
            <List
              dataSource={primaryReports}
              renderItem={renderReportEntry}
            />
            {supportingReports.length > 0 ? (
              <Collapse
                ghost
                size="small"
                className="training-report-supporting"
                items={[
                  {
                    key: "supporting-reports",
                    label: `其他报告（${String(supportingReports.length)}）`,
                    children: <List dataSource={supportingReports} renderItem={renderReportEntry} />,
                  },
                ]}
              />
            ) : null}
          </section>
        ) : (
          <PanelState
            compact
            embedded
            eyebrow="训练报告"
            title="暂无报告信息"
            description="当前还没有可展示的训练运营报告时间线。"
            tone="warning"
          />
        )}

      </Space>
    </Card>
  );
}

export const TrainingOpsReports = memo(TrainingOpsReportsComponent);
