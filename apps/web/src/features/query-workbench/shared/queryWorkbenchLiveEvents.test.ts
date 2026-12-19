// 前端测试：覆盖查询工作台实时事件中的 pipeline stage 与仲裁拒绝解析。

import { describe, expect, it } from "vitest";

import type { QueryEvent } from "../../../types/api";
import {
  extractPipelineStageEvents,
  isPipelineStageEvent,
  parsePipelineStageEvent,
  pipelineStageColor,
  summarizeLiveEvent,
  summarizePipelineStageEvent,
} from "./queryWorkbenchLiveEvents";
import {
  extractArbitrationRejectionEvents,
  formatArbitrationRejectionReason,
  formatArbitrationSlotLabel,
  summarizeArbitrationRejectionEvent,
} from "./queryWorkbenchArbitration";

function buildPipelineEvent(payload: Record<string, unknown>): QueryEvent {
  return {
    event_type: "pipeline_stage",
    session_id: "session-1",
    timestamp: "2026-06-05T00:00:00Z",
    payload,
  };
}

describe("queryWorkbenchLiveEvents pipeline stage parsing", () => {
  it("parses pipeline_stage payloads into a stable frontend shape", () => {
    const event = buildPipelineEvent({
      stage: "planning",
      status: "succeeded",
      module: "planning",
      message: "逻辑计划完成",
      summary: { step_count: 2 },
      metrics: { elapsed_ms: 120 },
      warnings: ["missing limit"],
      guard_flags: [{ code: "compiled_step_graph_drift" }],
      repair_hints: [{ strategy: "operator_chain_patch" }],
      trace_id: "trace-planning-1",
      input_summary: { question: "上月营收" },
      output_summary: { step_count: 2 },
      evidence_refs: [{ type: "metric", name: "营收" }],
      risk_flags: [{ code: "schema_drift", severity: "medium" }],
      duration_ms: 18,
      visible_level: "user",
      error: { code: "none" },
      user_summary: "规划已完成",
      technical_detail: { candidate_tables: ["orders"] },
      timestamp: "2026-06-05T00:00:01Z",
    });

    const parsed = parsePipelineStageEvent(event);

    expect(parsed).toEqual({
      stage: "planning",
      status: "succeeded",
      module: "planning",
      message: "逻辑计划完成",
      summary: { step_count: 2 },
      metrics: { elapsed_ms: 120 },
      warnings: ["missing limit"],
      guardFlags: [{ code: "compiled_step_graph_drift" }],
      repairHints: [{ strategy: "operator_chain_patch" }],
      traceId: "trace-planning-1",
      inputSummary: { question: "上月营收" },
      outputSummary: { step_count: 2 },
      evidenceRefs: [{ type: "metric", name: "营收" }],
      riskFlags: [{ code: "schema_drift", severity: "medium" }],
      durationMs: 18,
      visibleLevel: "user",
      error: { code: "none" },
      userSummary: "规划已完成",
      technicalDetail: { candidate_tables: ["orders"] },
      timestamp: "2026-06-05T00:00:01Z",
    });
    expect(isPipelineStageEvent(event)).toBe(true);
  });

  it("summarizes pipeline stages before generic live event handling", () => {
    const event = buildPipelineEvent({
      stage: "sql_generation",
      status: "pending",
      module: "approval",
      message: "等待用户批准执行",
    });

    expect(summarizePipelineStageEvent(event, 0)).toContain("SQL 草案 等待 / approval");
    expect(summarizeLiveEvent(event, 0)).toContain("SQL 草案 等待 / approval");
  });

  it("summarizes LLM stage traces with localized provider and route status", () => {
    const event: QueryEvent = {
      event_type: "llm_stage_trace",
      session_id: "session-1",
      timestamp: "2026-06-05T00:00:00Z",
      payload: {
        stage: "understanding",
        provider: "compatible_api",
        model: "provider/model-a",
        used_fallback: true,
      },
    };

    expect(summarizeLiveEvent(event, 0)).toBe(
      "2026-06-05T00:00:00Z - 理解 -> 兼容 API（回退链路） / provider/model-a",
    );
    expect(summarizeLiveEvent(event, 0)).not.toContain("compatible_api");
    expect(summarizeLiveEvent(event, 0)).not.toContain("(fallback)");
  });

  it("summarizes incomplete LLM stage traces without leaking raw unknown values", () => {
    const event: QueryEvent = {
      event_type: "llm_stage_trace",
      session_id: "session-1",
      timestamp: "2026-06-05T00:00:00Z",
      payload: {},
    };

    expect(summarizeLiveEvent(event, 4)).toBe("2026-06-05T00:00:00Z - 未记录 -> 未知（直接链路） / 未记录");
    expect(summarizeLiveEvent(event, 4)).not.toContain("unknown");
  });

  it("summarizes state transitions without leaking raw unknown values", () => {
    const event: QueryEvent = {
      event_type: "state_transition",
      session_id: "session-1",
      timestamp: "2026-06-05T00:00:00Z",
      payload: {},
    };

    expect(summarizeLiveEvent(event, 7)).toBe("2026-06-05T00:00:00Z - 状态切换 -> 未记录");
    expect(summarizeLiveEvent(event, 7)).not.toContain("state_transition");
    expect(summarizeLiveEvent(event, 7)).not.toContain("unknown");
  });

  it("keeps malformed pipeline payloads from breaking the event stream", () => {
    const event = buildPipelineEvent({
      stage: "planning",
      summary: { step_count: 2 },
    });

    expect(parsePipelineStageEvent(event)).toBeNull();
    expect(isPipelineStageEvent(event)).toBe(false);
    expect(summarizeLiveEvent(event, 3)).toBe("2026-06-05T00:00:00Z - pipeline_stage");
  });

  it("extracts pipeline events in chronological order from newest-first live events", () => {
    const events: QueryEvent[] = [
      buildPipelineEvent({ stage: "execution", status: "succeeded" }),
      {
        event_type: "state_transition",
        payload: { to_status: "executing" },
      },
      buildPipelineEvent({ stage: "understanding", status: "succeeded" }),
    ];

    expect(extractPipelineStageEvents(events).map((event) => event.stage)).toEqual([
      "understanding",
      "execution",
    ]);
  });

  it("maps pipeline status to timeline colors", () => {
    expect(pipelineStageColor("failed")).toBe("red");
    expect(pipelineStageColor("pending")).toBe("gold");
    expect(pipelineStageColor("succeeded")).toBe("green");
    expect(pipelineStageColor("started")).toBe("blue");
  });
});

describe("queryWorkbench arbitration rejection parsing", () => {
  it("extracts and deduplicates rejection events from understanding trace contracts and decisions", () => {
    const events = extractArbitrationRejectionEvents({
      llm_arbitration_contract: {
        rejection_events: [
          {
            slot: "result_limit",
            reason: "implicit_global_top_one",
            message: "LLM 建议返回 Top1，但问题未显式要求单条结果。",
          },
        ],
      },
      llm_arbitration_decisions: [
        {
          slot: "result_limit",
          action: "rejected",
          decision_source: "heuristic",
          resolution_code: "heuristic_confirmed",
          rejection_events: [
            {
              slot: "result_limit",
              reason: "implicit_global_top_one",
              message: "LLM 建议返回 Top1，但问题未显式要求单条结果。",
            },
          ],
        },
      ],
    });

    expect(events).toEqual([
      {
        slot: "result_limit",
        reason: "implicit_global_top_one",
        message: "LLM 建议返回 Top1，但问题未显式要求单条结果。",
        action: "rejected",
        decisionSource: "heuristic",
        resolutionCode: "heuristic_confirmed",
      },
    ]);
    expect(formatArbitrationSlotLabel(events[0].slot)).toBe("结果限制");
    expect(formatArbitrationRejectionReason(events[0].reason)).toBe("未显式要求 Top1");
    expect(summarizeArbitrationRejectionEvent(events[0])).toContain("结果限制：未显式要求 Top1");
  });

  it("keeps malformed rejection payloads from breaking operations diagnostics", () => {
    expect(
      extractArbitrationRejectionEvents({
        llm_arbitration_contract: { rejection_events: [{ slot: "metrics" }, "noise"] },
        llm_arbitration_decisions: "noise",
      }),
    ).toEqual([]);
  });
});
