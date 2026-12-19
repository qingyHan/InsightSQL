// 前端测试：覆盖 record 读取、类型守卫和目标可见性工具。

import { describe, expect, it } from "vitest";
import { readNumber, readString, isRecord, isTargetVisible } from "./recordHelpers";

describe("readNumber", () => {
  it("returns finite numbers as-is", () => {
    expect(readNumber(42)).toBe(42);
    expect(readNumber(-3.14)).toBe(-3.14);
    expect(readNumber(0)).toBe(0);
  });

  it("parses numeric strings", () => {
    expect(readNumber("123")).toBe(123);
    expect(readNumber("0")).toBe(0);
  });

  it("returns 0 for non-numeric values", () => {
    expect(readNumber(undefined)).toBe(0);
    expect(readNumber(null)).toBe(0);
    expect(readNumber("abc")).toBe(0);
    expect(readNumber(NaN)).toBe(0);
    expect(readNumber(Infinity)).toBe(0);
  });
});

describe("readString", () => {
  it("returns non-empty strings as-is", () => {
    expect(readString("hello")).toBe("hello");
  });

  it("returns default fallback for non-string values", () => {
    expect(readString(undefined)).toBe("待记录");
    expect(readString(null)).toBe("待记录");
    expect(readString(42)).toBe("待记录");
  });

  it("returns fallback for whitespace-only strings", () => {
    expect(readString("   ")).toBe("待记录");
    expect(readString("")).toBe("待记录");
  });

  it("uses custom fallback when provided", () => {
    expect(readString(undefined, "N/A")).toBe("N/A");
    expect(readString("", "N/A")).toBe("N/A");
  });

  it("returns empty string when fallback is explicitly empty", () => {
    expect(readString(null, "")).toBe("");
  });
});

describe("isRecord", () => {
  it("returns true for plain objects", () => {
    expect(isRecord({})).toBe(true);
    expect(isRecord({ key: "value" })).toBe(true);
  });

  it("returns false for arrays", () => {
    expect(isRecord([])).toBe(false);
    expect(isRecord([1, 2, 3])).toBe(false);
  });

  it("returns false for null and primitives", () => {
    expect(isRecord(null)).toBe(false);
    expect(isRecord(undefined)).toBe(false);
    expect(isRecord("string")).toBe(false);
    expect(isRecord(42)).toBe(false);
  });
});

describe("isTargetVisible", () => {
  it("returns true for normal status", () => {
    expect(isTargetVisible({ status: "active" })).toBe(true);
    expect(isTargetVisible({ status: "" })).toBe(true);
    expect(isTargetVisible({})).toBe(true);
  });

  it("returns false for dropped or deprecated", () => {
    expect(isTargetVisible({ status: "dropped" })).toBe(false);
    expect(isTargetVisible({ status: "deprecated" })).toBe(false);
  });

  it("returns false for non-record values", () => {
    expect(isTargetVisible(null)).toBe(false);
    expect(isTargetVisible("string")).toBe(false);
    expect(isTargetVisible([])).toBe(false);
  });
});
