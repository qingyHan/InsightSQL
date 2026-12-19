import { useEffect, useRef } from "react";
import { BarChart, FunnelChart, GaugeChart, HeatmapChart, LineChart, PieChart, ScatterChart, TreemapChart } from "echarts/charts";
import { GridComponent, LegendComponent, TitleComponent, TooltipComponent, VisualMapComponent } from "echarts/components";
import { init, use as registerEChartsModules, type ECharts, type EChartsCoreOption } from "echarts/core";
import { CanvasRenderer } from "echarts/renderers";

registerEChartsModules([
  BarChart,
  LineChart,
  PieChart,
  GaugeChart,
  HeatmapChart,
  ScatterChart,
  TreemapChart,
  FunnelChart,
  GridComponent,
  LegendComponent,
  TitleComponent,
  TooltipComponent,
  VisualMapComponent,
  CanvasRenderer,
]);

interface ChartViewProps {
  option: EChartsCoreOption;
  height?: number;
  onPointClick?: (params: { name?: string; value?: unknown; seriesName?: string }) => void;
  activeCategory?: string;
}

export function ChartView({ option, height = 320, onPointClick, activeCategory }: ChartViewProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<ECharts | null>(null);
  /** 避免父组件每轮传入新的 onPointClick 引用时触发 effect 清理并 dispose 整张图 */
  const onPointClickRef = useRef(onPointClick);
  onPointClickRef.current = onPointClick;

  useEffect(() => {
    if (!containerRef.current) {
      return;
    }
    const chart = chartRef.current ?? init(containerRef.current);
    chartRef.current = chart;
    chart.setOption(option);
    const normalizedOption = chart.getOption() as {
      xAxis?: Array<{ data?: string[] }> | { data?: string[] };
      series?: Array<{ type?: string; data?: Array<{ name?: string } | unknown> }>;
    };
    const series = Array.isArray(normalizedOption.series) ? normalizedOption.series : [];
    const xAxis = Array.isArray(normalizedOption.xAxis) ? normalizedOption.xAxis[0] : normalizedOption.xAxis;
    const xAxisData = Array.isArray(xAxis?.data) ? xAxis.data.map((item) => String(item)) : [];
    const activeIndex = activeCategory ? xAxisData.findIndex((item) => item === activeCategory) : -1;
    series.forEach((_, seriesIndex) => {
      chart.dispatchAction({ type: "downplay", seriesIndex });
    });
    if (activeCategory) {
      series.forEach((seriesItem, seriesIndex) => {
        const pieIndex = Array.isArray(seriesItem.data)
          ? seriesItem.data.findIndex((item) => typeof item === "object" && item !== null && "name" in item && String(item.name) === activeCategory)
          : -1;
        const targetIndex = pieIndex >= 0 ? pieIndex : activeIndex;
        if (targetIndex >= 0) {
          chart.dispatchAction({ type: "highlight", seriesIndex, dataIndex: targetIndex });
          chart.dispatchAction({ type: "showTip", seriesIndex, dataIndex: targetIndex });
        }
      });
    }
    const resize = () => chart.resize();
    const clickHandler = (params: { name?: string; value?: unknown; seriesName?: string }) => {
      onPointClickRef.current?.(params);
    };
    chart.on("click", clickHandler);
    window.addEventListener("resize", resize);

    // ResizeObserver: 监听容器宽度变化（如侧边栏折叠），触发 ECharts 重新布局
    let resizeTimer: ReturnType<typeof setTimeout> | null = null;
    const observer = new ResizeObserver(() => {
      if (resizeTimer) clearTimeout(resizeTimer);
      resizeTimer = setTimeout(() => chart.resize(), 100);
    });
    if (containerRef.current) observer.observe(containerRef.current);

    return () => {
      window.removeEventListener("resize", resize);
      chart.off("click", clickHandler);
      observer.disconnect();
      if (resizeTimer) clearTimeout(resizeTimer);
      chart.dispose();
      chartRef.current = null;
    };
  }, [activeCategory, option]);

  return (
    <div className="chart-surface">
      <div ref={containerRef} style={{ height, width: "100%" }} />
    </div>
  );
}
