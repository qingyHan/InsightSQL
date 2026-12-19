import { create } from "zustand";
import type {
  ChartSelectionFilter,
  HistoryFocus,
  HistoryScope,
  LeftRailView,
  WorkspaceView,
} from "../features/query-workbench/shared";

export const WORKBENCH_STATE_STORAGE_KEY = "insightsql-query-workbench-state";
export const WORKBENCH_STATE_PERSIST_VERSION = 1 as const;
const AUTO_APPROVE_STORAGE_KEY = "insightsql-auto-approve";
const DEFAULT_QUESTION = "";
const DEFAULT_FOLLOW_UP_QUESTION = "";
const BANNED_HARDCODED_QUESTION = "上个月哪个门店营收下滑最明显？";

function readStoredBoolean(storageKey: string, fallback: boolean) {
  if (typeof window === "undefined") {
    return fallback;
  }
  try {
    return window.localStorage.getItem(storageKey) === "true";
  } catch {
    return fallback;
  }
}

function writeStoredBoolean(storageKey: string, value: boolean) {
  if (typeof window === "undefined") {
    return;
  }
  try {
    window.localStorage.setItem(storageKey, String(value));
  } catch {
    // Ignore local persistence failures.
  }
}

export interface PersistedWorkbenchState {
  datasourceId?: string;
  question?: string;
  followUpQuestion?: string;
  activeSessionId?: string;
  historyKeyword?: string;
  historyStatus?: string;
  historyDatasourceId?: string;
  historyScope?: HistoryScope;
  historyFocus?: HistoryFocus;
  workspaceView?: WorkspaceView;
  leftRailView?: LeftRailView;
}

type PersistedWorkbenchEnvelope = {
  v: typeof WORKBENCH_STATE_PERSIST_VERSION;
  data: PersistedWorkbenchState;
};

/** 读取工作台 localStorage：支持 `{ v, data }` 信封；版本不匹配或未知结构时回退为空对象。 */
export function readWorkbenchPersistedStateFromStorage(): PersistedWorkbenchState {
  if (typeof window === "undefined") {
    return {};
  }
  try {
    const raw = window.localStorage.getItem(WORKBENCH_STATE_STORAGE_KEY);
    if (!raw) {
      return {};
    }
    const parsed = JSON.parse(raw) as unknown;
    if (parsed && typeof parsed === "object" && "v" in parsed && "data" in parsed) {
      const env = parsed as Partial<PersistedWorkbenchEnvelope>;
      if (env.v === WORKBENCH_STATE_PERSIST_VERSION && env.data && typeof env.data === "object") {
        return env.data as PersistedWorkbenchState;
      }
      return {};
    }
    return parsed as PersistedWorkbenchState;
  } catch {
    return {};
  }
}

export function wrapWorkbenchPersistedState(data: PersistedWorkbenchState): PersistedWorkbenchEnvelope {
  return { v: WORKBENCH_STATE_PERSIST_VERSION, data };
}

export interface QueryWorkbenchState {
  // Core Session
  datasourceId: string | undefined;
  question: string;
  followUpQuestion: string;
  activeSessionId: string | undefined;
  clarificationAnswers: Record<string, string>;
  submitting: boolean;

  // History & Filters
  historyKeyword: string;
  historyStatus: string;
  historyDatasourceId: string;
  historyScope: HistoryScope;
  historyFocus: HistoryFocus;
  deferredHistoryKeyword: string;

  // Chart & UI
  chartFilters: ChartSelectionFilter[];
  chartOverrides: Record<string, string>;
  workspaceView: WorkspaceView;
  leftRailView: LeftRailView;
  autoApprove: boolean;

  // Actions
  setDatasourceId: (value: string | undefined) => void;
  setQuestion: (value: string) => void;
  setFollowUpQuestion: (value: string) => void;
  setActiveSessionId: (value: string | undefined) => void;
  setClarificationAnswers: (value: Record<string, string>) => void;
  setSubmitting: (value: boolean) => void;
  setHistoryKeyword: (value: string) => void;
  setHistoryStatus: (value: string) => void;
  setHistoryDatasourceId: (value: string) => void;
  setHistoryScope: (value: HistoryScope) => void;
  setHistoryFocus: (value: HistoryFocus) => void;
  setChartFilters: (value: ChartSelectionFilter[] | ((current: ChartSelectionFilter[]) => ChartSelectionFilter[])) => void;
  setChartOverrides: (value: Record<string, string> | ((current: Record<string, string>) => Record<string, string>)) => void;
  setAutoApprove: (value: boolean) => void;
  setWorkspaceView: (value: WorkspaceView) => void;
  setLeftRailView: (value: LeftRailView) => void;

  resetAll: () => void;
  resetHistoryFilters: () => void;
}

export const useQueryWorkbenchStore = create<QueryWorkbenchState>((set, _get) => {
  const persisted = readWorkbenchPersistedStateFromStorage();

  // 修复本地缓存：如果本地存留了上个版本的傻瓜默认问题，强制将其清空为空状态
  let initialQuestion = persisted.question ?? DEFAULT_QUESTION;
  if (initialQuestion === BANNED_HARDCODED_QUESTION) {
    initialQuestion = "";
  }
  let initialFollowUp = persisted.followUpQuestion ?? DEFAULT_FOLLOW_UP_QUESTION;
  if (initialFollowUp === "继续分析原因") {
    initialFollowUp = "";
  }

  return {
    datasourceId: persisted.datasourceId,
    question: initialQuestion,
    followUpQuestion: initialFollowUp,
    activeSessionId: persisted.activeSessionId,
    clarificationAnswers: {},
    submitting: false,

    historyKeyword: persisted.historyKeyword ?? "",
    historyStatus: persisted.historyStatus ?? "all",
    historyDatasourceId: persisted.historyDatasourceId ?? "all",
    historyScope: persisted.historyScope ?? "all",
    historyFocus: persisted.historyFocus ?? "all",
    deferredHistoryKeyword: "",

    chartFilters: [],
    chartOverrides: {},
    workspaceView: (persisted.workspaceView ?? "overview") as WorkspaceView,
    leftRailView: (persisted.leftRailView ?? "compose") as LeftRailView,
    autoApprove: readStoredBoolean(AUTO_APPROVE_STORAGE_KEY, false),

    setDatasourceId: (value) => set({ datasourceId: value }),
    setQuestion: (value) => set({ question: value }),
    setFollowUpQuestion: (value) => set({ followUpQuestion: value }),
    setActiveSessionId: (value) => set({ activeSessionId: value }),
    setClarificationAnswers: (value) => set({ clarificationAnswers: value }),
    setSubmitting: (value) => set({ submitting: value }),
    setHistoryKeyword: (value) => set({ historyKeyword: value }),
    setHistoryStatus: (value) => set({ historyStatus: value }),
    setHistoryDatasourceId: (value) => set({ historyDatasourceId: value }),
    setHistoryScope: (value) => set({ historyScope: value }),
    setHistoryFocus: (value) => set({ historyFocus: value }),
    setChartFilters: (value) => set((state) => ({ chartFilters: typeof value === "function" ? value(state.chartFilters) : value })),
    setChartOverrides: (value) => set((state) => ({ chartOverrides: typeof value === "function" ? value(state.chartOverrides) : value })),
    setAutoApprove: (value) => {
      writeStoredBoolean(AUTO_APPROVE_STORAGE_KEY, value);
      set({ autoApprove: value });
    },
    setWorkspaceView: (value) => set({ workspaceView: value }),
    setLeftRailView: (value) => set({ leftRailView: value }),

    resetAll: () => set({
      activeSessionId: undefined,
      question: DEFAULT_QUESTION,
      submitting: false,
      clarificationAnswers: {},
      chartFilters: [],
      chartOverrides: {},
    }),
    resetHistoryFilters: () => set({
      historyKeyword: "",
      historyStatus: "all",
      historyDatasourceId: "all",
      historyScope: "all",
      historyFocus: "all",
    }),
  };
});

useQueryWorkbenchStore.subscribe((state) => {
  if (typeof window === "undefined") return;
  const data: PersistedWorkbenchState = {
    datasourceId: state.datasourceId,
    question: state.question,
    followUpQuestion: state.followUpQuestion,
    historyKeyword: state.historyKeyword,
    historyStatus: state.historyStatus,
    historyDatasourceId: state.historyDatasourceId,
    historyScope: state.historyScope,
    historyFocus: state.historyFocus,
    workspaceView: state.workspaceView,
    leftRailView: state.leftRailView,
    activeSessionId: state.activeSessionId,
  };
  try {
    window.localStorage.setItem(WORKBENCH_STATE_STORAGE_KEY, JSON.stringify(wrapWorkbenchPersistedState(data)));
  } catch {
    // Ignore persistence errors
  }
});
