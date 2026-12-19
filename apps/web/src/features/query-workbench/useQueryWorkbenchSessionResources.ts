import { message } from "antd";
import { startTransition, useEffect, useState } from "react";

import { getSession, getSessionBriefing, getSessionEventsUrl, getSessionHandoff, listSessionFeedback } from "../../services/api";
import type { QueryEvent, QuerySession, QuerySessionBriefing, QuerySessionFeedback, QuerySessionHandoff } from "../../types/api";

type WsConnectionStatus = "connecting" | "connected" | "reconnecting" | "closed";

interface UseQueryWorkbenchSessionResourcesParams {
  activeSession?: QuerySession;
}

export function useQueryWorkbenchSessionResources({
  activeSession,
}: UseQueryWorkbenchSessionResourcesParams) {
  const activeSessionId = activeSession?.id;
  const [sessionDetail, setSessionDetail] = useState<QuerySession | null>(null);
  const [liveEvents, setLiveEvents] = useState<QueryEvent[]>([]);
  const [feedbackEntries, setFeedbackEntries] = useState<QuerySessionFeedback[]>([]);
  const [sessionBriefing, setSessionBriefing] = useState<QuerySessionBriefing | null>(null);
  const [sessionHandoff, setSessionHandoff] = useState<QuerySessionHandoff | null>(null);
  const [wsStatus, setWsStatus] = useState<WsConnectionStatus>("closed");

  useEffect(() => {
    if (!activeSessionId) {
      setSessionDetail(null);
      return;
    }
    void getSession(activeSessionId)
      .then((payload) => {
        startTransition(() => setSessionDetail(payload));
      })
      .catch(() => {
        startTransition(() => setSessionDetail(null));
        message.warning({ content: "加载会话详情失败", key: "qw-session-detail" });
      });
  }, [activeSessionId, activeSession?.status, activeSession?.updated_at]);

  useEffect(() => {
    if (!activeSessionId) {
      setLiveEvents([]);
      setWsStatus("closed");
      return;
    }
    setLiveEvents([]);
    const sessionId = activeSessionId;

    const maxRetries = 8;
    let retryCount = 0;
    let ws: WebSocket | null = null;
    let retryTimer: ReturnType<typeof setTimeout>;
    let disposed = false;

    function connect() {
      if (disposed) return;
      setWsStatus(retryCount === 0 ? "connecting" : "reconnecting");
      ws = new WebSocket(getSessionEventsUrl(sessionId));

      ws.onopen = () => {
        retryCount = 0;
        setWsStatus("connected");
      };

      ws.onmessage = (event) => {
        try {
          const raw = JSON.parse(event.data) as { event_type?: string };
          if (raw && typeof raw === "object" && raw.event_type === "heartbeat") {
            return;
          }
          const payload = raw as QueryEvent;
          startTransition(() => {
            setLiveEvents((current) => [payload, ...current].slice(0, 50));
          });
        } catch {
          // Ignore malformed events.
        }
      };

      ws.onclose = () => {
        if (disposed) return;
        if (retryCount < maxRetries) {
          const delay = Math.min(1000 * 2 ** retryCount, 30000);
          retryTimer = setTimeout(connect, delay);
          retryCount++;
        } else {
          setWsStatus("closed");
        }
      };

      ws.onerror = () => {
        // onclose will fire after onerror, triggering reconnection.
        ws?.close();
      };
    }

    connect();

    return () => {
      disposed = true;
      clearTimeout(retryTimer);
      ws?.close();
    };
  }, [activeSessionId]);

  useEffect(() => {
    if (!activeSessionId) {
      setFeedbackEntries([]);
      return;
    }
    void listSessionFeedback(activeSessionId)
      .then((payload) => {
        startTransition(() => setFeedbackEntries(payload));
      })
      .catch(() => {
        startTransition(() => setFeedbackEntries([]));
        message.warning({ content: "加载会话反馈失败", key: "qw-session-feedback" });
      });
  }, [activeSessionId]);

  useEffect(() => {
    if (!activeSessionId) {
      setSessionBriefing(null);
      return;
    }
    void getSessionBriefing(activeSessionId)
      .then((payload) => {
        startTransition(() => setSessionBriefing(payload));
      })
      .catch(() => {
        startTransition(() => setSessionBriefing(null));
        message.warning({ content: "加载会话简报失败", key: "qw-session-briefing" });
      });
  }, [activeSessionId]);

  useEffect(() => {
    if (!activeSessionId) {
      setSessionHandoff(null);
      return;
    }
    void getSessionHandoff(activeSessionId)
      .then((payload) => {
        startTransition(() => setSessionHandoff(payload));
      })
      .catch(() => {
        startTransition(() => setSessionHandoff(null));
        message.warning({ content: "加载会话交接信息失败", key: "qw-session-handoff" });
      });
  }, [activeSessionId]);

  return {
    sessionDetail,
    feedbackEntries,
    liveEvents,
    sessionBriefing,
    sessionHandoff,
    setFeedbackEntries,
    wsStatus,
  };
}
