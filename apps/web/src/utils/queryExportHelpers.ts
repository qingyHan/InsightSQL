import { message } from "antd";

import {
  downloadSessionArchiveZip,
  downloadSessionBriefingMarkdown,
  downloadSessionEvidenceJson,
  downloadSessionHandoffMarkdown,
  downloadSessionReportHtml,
  downloadSessionReportPdf,
  downloadSessionShareMarkdown,
} from "../services/api";
import { downloadBlobAsset } from "./downloads";

type SetSubmitting = (value: boolean) => void;

interface SessionExportSpec {
  download: (sessionId: string) => Promise<Blob>;
  filename: (sessionId: string) => string;
  successLabel: string;
  failureLabel: string;
}

function requireSessionId(sessionId?: string): sessionId is string {
  if (sessionId) {
    return true;
  }
  message.warning("当前会话还不可导出");
  return false;
}

async function runSessionExport(sessionId: string | undefined, setSubmitting: SetSubmitting, spec: SessionExportSpec) {
  if (!requireSessionId(sessionId)) {
    return;
  }

  setSubmitting(true);
  try {
    await downloadBlobAsset(() => spec.download(sessionId), {
      filename: spec.filename(sessionId),
      successMessage: `${spec.successLabel}已导出`,
      failureMessage: spec.failureLabel,
    });
  } finally {
    setSubmitting(false);
  }
}

export async function exportReportHtml(sessionId: string | undefined, setSubmitting: SetSubmitting) {
  await runSessionExport(sessionId, setSubmitting, {
    download: downloadSessionReportHtml,
    filename: (value) => `query-session-${value}-report.html`,
    successLabel: "HTML 报告",
    failureLabel: "HTML 报告导出失败",
  });
}

export async function exportReportPdf(sessionId: string | undefined, setSubmitting: SetSubmitting) {
  await runSessionExport(sessionId, setSubmitting, {
    download: downloadSessionReportPdf,
    filename: (value) => `query-session-${value}-report.pdf`,
    successLabel: "PDF 报告",
    failureLabel: "PDF 报告导出失败",
  });
}

export async function exportEvidencePack(sessionId: string | undefined, setSubmitting: SetSubmitting) {
  await runSessionExport(sessionId, setSubmitting, {
    download: downloadSessionEvidenceJson,
    filename: (value) => `query-session-${value}-evidence.json`,
    successLabel: "证据包",
    failureLabel: "证据包导出失败",
  });
}

export async function exportBriefingMarkdown(sessionId: string | undefined, setSubmitting: SetSubmitting) {
  await runSessionExport(sessionId, setSubmitting, {
    download: downloadSessionBriefingMarkdown,
    filename: (value) => `query-session-${value}-briefing.md`,
    successLabel: "会话简报",
    failureLabel: "会话简报导出失败",
  });
}

export async function exportShareMarkdown(sessionId: string | undefined, setSubmitting: SetSubmitting) {
  await runSessionExport(sessionId, setSubmitting, {
    download: downloadSessionShareMarkdown,
    filename: (value) => `query-session-${value}-share.md`,
    successLabel: "分享摘要",
    failureLabel: "分享摘要导出失败",
  });
}

export async function exportHandoffMarkdown(sessionId: string | undefined, setSubmitting: SetSubmitting) {
  await runSessionExport(sessionId, setSubmitting, {
    download: downloadSessionHandoffMarkdown,
    filename: (value) => `query-session-${value}-handoff.md`,
    successLabel: "交接单",
    failureLabel: "交接单导出失败",
  });
}

export async function exportArchiveZip(sessionId: string | undefined, setSubmitting: SetSubmitting) {
  await runSessionExport(sessionId, setSubmitting, {
    download: downloadSessionArchiveZip,
    filename: (value) => `query-session-${value}-archive.zip`,
    successLabel: "完整归档",
    failureLabel: "完整归档导出失败",
  });
}
