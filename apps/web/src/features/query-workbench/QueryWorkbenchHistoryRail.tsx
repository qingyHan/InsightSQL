import { HistoryOutlined, LeftOutlined, RightOutlined } from "@ant-design/icons";
import { Drawer, Grid, Tooltip } from "antd";
import { useState, type ComponentProps } from "react";

import { QueryWorkbenchHistoryCard } from "./QueryWorkbenchHistoryCard";

interface QueryWorkbenchHistoryRailProps {
  historyCardProps: ComponentProps<typeof QueryWorkbenchHistoryCard>;
}

export function QueryWorkbenchHistoryRail({ historyCardProps }: QueryWorkbenchHistoryRailProps) {
  const screens = Grid.useBreakpoint();
  const [historyCollapsed, setHistoryCollapsed] = useState(true);
  const compact = !screens.lg;

  if (compact) {
    return (
      <>
        <Tooltip title="打开查询历史">
          <button
            type="button"
            className="wb-history-mobile-trigger"
            onClick={() => setHistoryCollapsed(false)}
            aria-label="打开查询历史"
          >
            <HistoryOutlined />
          </button>
        </Tooltip>
        <Drawer
          className="wb-history-drawer"
          title="查询历史"
          placement={screens.md ? "left" : "bottom"}
          width={screens.md ? 360 : undefined}
          height={screens.md ? undefined : "78dvh"}
          open={!historyCollapsed}
          onClose={() => setHistoryCollapsed(true)}
        >
          <QueryWorkbenchHistoryCard {...historyCardProps} hidden={false} />
        </Drawer>
      </>
    );
  }

  return (
    <>
      <aside className={`wb-history ${historyCollapsed ? "wb-history-hidden" : ""}`}>
        <QueryWorkbenchHistoryCard {...historyCardProps} hidden={false} />
      </aside>
      <Tooltip title={historyCollapsed ? "展开会话列表" : "折叠会话列表"}>
        <button
          type="button"
          className="wb-history-toggle"
          onClick={() => setHistoryCollapsed((current) => !current)}
          aria-label={historyCollapsed ? "展开会话列表" : "折叠会话列表"}
        >
          {historyCollapsed ? <RightOutlined /> : <LeftOutlined />}
        </button>
      </Tooltip>
    </>
  );
}
