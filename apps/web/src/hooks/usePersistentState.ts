import { useEffect, useState } from "react";

import { readStoredJson, writeStoredJson } from "../utils/workspaceState";

export function usePersistentState<T>(storageKey: string, initialValue: T) {
  const [state, setState] = useState<T>(() => readStoredJson<T>(storageKey, initialValue));

  useEffect(() => {
    writeStoredJson(storageKey, state);
  }, [state, storageKey]);

  return [state, setState] as const;
}
