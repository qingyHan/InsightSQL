// 前端测试：覆盖运行态指标读取、计数、耗时和比率格式化工具。

import { describe, expect, it } from "vitest";
import {
  formatRuntimeElapsed,
  formatRuntimeRate,
  readCountRuntimeMetric,
  readNumericRuntimeMetric,
  readStringRuntimeMetric,
} from "./runtimeMetrics";

describe("readNumericRuntimeMetric", () => {
  it("returns numeric value when present", () => {
    expect(readNumericRuntimeMetric({ a: 42 }, "a")).toBe(42);
  });
  it("returns undefined for missing key or non-number", () => {
    expect(readNumericRuntimeMetric({ a: "x" }, "a")).toBeUndefined();
    expect(readNumericRuntimeMetric({}, "a")).toBeUndefined();
    expect(readNumericRuntimeMetric(null, "a")).toBeUndefined();
    expect(readNumericRuntimeMetric(undefined, "a")).toBeUndefined();
  });
});

describe("readStringRuntimeMetric", () => {
  it("returns trimmed string when non-empty", () => {
    expect(readStringRuntimeMetric({ x: "hello" }, "x")).toBe("hello");
  });
  it("returns undefined for empty or non-string", () => {
    expect(readStringRuntimeMetric({ x: "   " }, "x")).toBeUndefined();
    expect(readStringRuntimeMetric({ x: 1 }, "x")).toBeUndefined();
    expect(readStringRuntimeMetric({}, "x")).toBeUndefined();
  });
});

describe("readCountRuntimeMetric", () => {
  it("filters non-numeric entries", () => {
    const got = readCountRuntimeMetric({ m: { a: 1, b: "no", c: 3 } }, "m");
    expect(got).toEqual({ a: 1, c: 3 });
  });
  it("returns empty object on absent or non-object", () => {
    expect(readCountRuntimeMetric({}, "m")).toEqual({});
    expect(readCountRuntimeMetric({ m: [1, 2] }, "m")).toEqual({});
    expect(readCountRuntimeMetric({ m: null }, "m")).toEqual({});
  });
});

describe("formatRuntimeElapsed", () => {
  it("handles sub-second, sub-minute, and minute-scale", () => {
    expect(formatRuntimeElapsed(120)).toBe("120ms");
    expect(formatRuntimeElapsed(1500)).toBe("1.5s");
    expect(formatRuntimeElapsed(65000)).toBe("1m 5.0s");
  });
  it("handles undefined gracefully", () => {
    expect(formatRuntimeElapsed(undefined)).toBe("待记录");
  });
});

describe("formatRuntimeRate", () => {
  it("formats number to 1 decimal with %", () => {
    expect(formatRuntimeRate(99.987)).toBe("100.0%");
    expect(formatRuntimeRate(50)).toBe("50.0%");
    expect(formatRuntimeRate(0.5)).toBe("0.5%");
  });
  it("returns placeholder when undefined", () => {
    expect(formatRuntimeRate(undefined)).toBe("待记录");
  });
});
