export function formatQueryWorkbenchDisplayText(value: unknown) {
  return String(value ?? "")
    .trim()
    .replace(/基于\s+logical_plan\s+节点\s+\S+\s+编译\s*/gi, "")
    .replace(/\s*对应的计划片段为\s+[^。]+。?/gi, "")
    .replace(/当前 SQL 由 logical_plan compiler 生成。?/gi, "SQL 由查询计划编译生成。")
    .replace(/当前步骤对应的 plan segment：[^。]+。?/gi, "")
    .replace(/\s*fallback\s*状态/g, "回退状态")
    .replace(/\bfallback\b/g, "回退")
    .replace(/；\s*；/g, "；")
    .replace(/；\s*$/g, "")
    .trim();
}
