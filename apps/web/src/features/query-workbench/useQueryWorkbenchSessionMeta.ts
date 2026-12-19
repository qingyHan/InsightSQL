import { useMemo } from "react";

import type { QuerySession } from "../../types/api";
import { buildUnderstandingTraceAlert } from "./shared";

interface UseQueryWorkbenchSessionMetaParams {
  activeSession?: QuerySession;
  sessionMap: Record<string, QuerySession>;
}

export function useQueryWorkbenchSessionMeta({
  activeSession,
  sessionMap,
}: UseQueryWorkbenchSessionMetaParams) {
  const sessionChain = useMemo(() => {
    if (!activeSession) {
      return [] as QuerySession[];
    }
    const chain: QuerySession[] = [];
    let cursor: QuerySession | undefined = activeSession;
    while (cursor) {
      chain.unshift(cursor);
      cursor = cursor.parent_session_id ? sessionMap[cursor.parent_session_id] : undefined;
    }
    return chain;
  }, [activeSession, sessionMap]);

  const understandingTraceAlert = useMemo(
    () => buildUnderstandingTraceAlert(activeSession?.understanding_trace),
    [activeSession?.understanding_trace]
  );

  return {
    sessionChain,
    understandingTraceAlert,
  };
}
