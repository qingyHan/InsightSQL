type StorageKey = "localStorage" | "sessionStorage";

const STORAGE_KEYS: StorageKey[] = ["localStorage", "sessionStorage"];

function createMemoryStorage(): Storage {
  const store = new Map<string, string>();
  return {
    get length() {
      return store.size;
    },
    clear: () => {
      store.clear();
    },
    getItem: (key: string) => (store.has(key) ? (store.get(key) as string) : null),
    key: (index: number) => Array.from(store.keys())[index] ?? null,
    removeItem: (key: string) => {
      store.delete(key);
    },
    setItem: (key: string, value: string) => {
      store.set(key, String(value));
    },
  };
}

function needsStorageMock(target: Window & typeof globalThis, key: StorageKey): boolean {
  const descriptor = Object.getOwnPropertyDescriptor(target, key);
  if (!descriptor) {
    return true;
  }
  if ("value" in descriptor) {
    return typeof descriptor.value?.clear !== "function";
  }
  return true;
}

export function ensureWindowStorageMocks(target: Window & typeof globalThis): void {
  STORAGE_KEYS.forEach((key) => {
    if (!needsStorageMock(target, key)) {
      return;
    }
    Object.defineProperty(target, key, {
      configurable: true,
      value: createMemoryStorage(),
    });
  });
}
