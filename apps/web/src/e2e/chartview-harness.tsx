import React from "react";
import { createRoot } from "react-dom/client";

import { ChartView } from "../components/ChartView";

const option = {
  grid: { left: 40, right: 24, top: 32, bottom: 40 },
  tooltip: { trigger: "axis" },
  xAxis: {
    type: "category",
    data: ["华东", "华南", "华北", "西南"],
  },
  yAxis: { type: "value" },
  series: [
    {
      type: "bar",
      name: "营收",
      data: [120, 180, 96, 132],
      itemStyle: { color: "#2563eb" },
    },
  ],
};

function Harness() {
  return (
    <main
      data-testid="chartview-browser-harness"
      style={{
        width: "min(920px, 100%)",
        background: "#fff",
        border: "1px solid #d8e0ea",
        borderRadius: 8,
        padding: 16,
        boxSizing: "border-box",
      }}
    >
      <ChartView option={option} activeCategory="华南" height={360} />
    </main>
  );
}

createRoot(document.getElementById("root") as HTMLElement).render(
  <React.StrictMode>
    <Harness />
  </React.StrictMode>,
);
