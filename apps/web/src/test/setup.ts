// 覆盖前端 Vitest/jsdom 全局测试环境，补齐浏览器 API mock 与本地存储隔离。
import "@testing-library/jest-dom/vitest";
import { vi } from "vitest";

import { ensureWindowStorageMocks } from "./storageMocks";

class ResizeObserverMock {
  observe() {
    // jsdom 下无需执行实际观测。
  }

  unobserve() {
    // jsdom 下无需解除真实观测。
  }

  disconnect() {
    // jsdom 下无需释放真实观测资源。
  }
}

vi.stubGlobal("ResizeObserver", ResizeObserverMock);

Object.defineProperty(window, "matchMedia", {
  writable: true,
  value: vi.fn().mockImplementation((query: string) => ({
    matches: false,
    media: query,
    onchange: null,
    addListener: vi.fn(),
    removeListener: vi.fn(),
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    dispatchEvent: vi.fn(),
  })),
});

Object.defineProperty(HTMLElement.prototype, "scrollIntoView", {
  configurable: true,
  value: vi.fn(),
});

const jsdomGetComputedStyle = window.getComputedStyle.bind(window);
Object.defineProperty(window, "getComputedStyle", {
  configurable: true,
  value: (element: Element) => jsdomGetComputedStyle(element),
});

// 避免读取 Node 25 实验性 Web Storage getter；测试环境统一使用内存版 Storage。
ensureWindowStorageMocks(window);
