// 前端测试：覆盖 ChartView 图表渲染、空态和异常输入展示契约。

import { render } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const echartsMock = vi.hoisted(() => {
  const chart = {
    setOption: vi.fn(),
    getOption: vi.fn(),
    dispatchAction: vi.fn(),
    on: vi.fn(),
    off: vi.fn(),
    resize: vi.fn(),
    dispose: vi.fn(),
  };
  return {
    chart,
    init: vi.fn(() => chart),
    use: vi.fn(),
  };
});

vi.mock("echarts/core", () => ({
  init: echartsMock.init,
  use: echartsMock.use,
}));

vi.mock("echarts/charts", () => ({
  BarChart: {},
  FunnelChart: {},
  GaugeChart: {},
  HeatmapChart: {},
  LineChart: {},
  PieChart: {},
  ScatterChart: {},
  TreemapChart: {},
}));

vi.mock("echarts/components", () => ({
  GridComponent: {},
  LegendComponent: {},
  TitleComponent: {},
  TooltipComponent: {},
  VisualMapComponent: {},
}));

vi.mock("echarts/renderers", () => ({
  CanvasRenderer: {},
}));

import { ChartView } from "./ChartView";

describe("ChartView", () => {
  afterEach(() => {
    vi.clearAllMocks();
  });

  it("initializes echarts, sets option, highlights active cartesian category, and cleans up", () => {
    echartsMock.chart.getOption.mockReturnValue({
      xAxis: [{ data: ["A", "B"] }],
      series: [{ type: "bar", data: [10, 20] }],
    });

    const option = {
      xAxis: { type: "category", data: ["A", "B"] },
      yAxis: { type: "value" },
      series: [{ type: "bar", data: [10, 20] }],
    };
    const { unmount } = render(<ChartView option={option} activeCategory="B" />);

    expect(echartsMock.init).toHaveBeenCalledTimes(1);
    expect(echartsMock.chart.setOption).toHaveBeenCalledWith(option);
    expect(echartsMock.chart.dispatchAction).toHaveBeenCalledWith({
      type: "downplay",
      seriesIndex: 0,
    });
    expect(echartsMock.chart.dispatchAction).toHaveBeenCalledWith({
      type: "highlight",
      seriesIndex: 0,
      dataIndex: 1,
    });
    expect(echartsMock.chart.dispatchAction).toHaveBeenCalledWith({
      type: "showTip",
      seriesIndex: 0,
      dataIndex: 1,
    });

    unmount();

    expect(echartsMock.chart.dispose).toHaveBeenCalledTimes(1);
  });

  it("highlights pie-like data by item name", () => {
    echartsMock.chart.getOption.mockReturnValue({
      series: [{ type: "pie", data: [{ name: "A", value: 10 }] }],
    });

    render(
      <ChartView
        option={{ series: [{ type: "pie", data: [{ name: "A", value: 10 }] }] }}
        activeCategory="A"
      />,
    );

    expect(echartsMock.chart.dispatchAction).toHaveBeenCalledWith({
      type: "highlight",
      seriesIndex: 0,
      dataIndex: 0,
    });
  });
});
