// 覆盖测试 storage mock 安装过程不会触发 localStorage/sessionStorage getter。

import { describe, expect, it } from "vitest";

import { ensureWindowStorageMocks } from "./storageMocks";

describe("ensureWindowStorageMocks", () => {
  it("installs test storage without reading localStorage getters", () => {
    const target = {};
    const touchedKeys: string[] = [];

    Object.defineProperty(target, "localStorage", {
      configurable: true,
      get() {
        touchedKeys.push("localStorage");
        throw new Error("localStorage getter should not be read");
      },
    });
    Object.defineProperty(target, "sessionStorage", {
      configurable: true,
      get() {
        touchedKeys.push("sessionStorage");
        throw new Error("sessionStorage getter should not be read");
      },
    });

    ensureWindowStorageMocks(target as Window & typeof globalThis);

    const localStorage = Object.getOwnPropertyDescriptor(target, "localStorage")?.value as Storage;
    const sessionStorage = Object.getOwnPropertyDescriptor(target, "sessionStorage")?.value as Storage;

    expect(touchedKeys).toEqual([]);
    expect(localStorage.getItem("missing")).toBeNull();
    expect(sessionStorage.getItem("missing")).toBeNull();
  });
});
