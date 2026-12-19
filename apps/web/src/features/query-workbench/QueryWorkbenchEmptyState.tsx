import { DatabaseOutlined, SearchOutlined } from "@ant-design/icons";
import { Button } from "antd";

interface QueryWorkbenchEmptyStateProps {
  compact: boolean;
  hasDatasources: boolean;
  onNavigate?: (tabKey: string) => void;
}

export function QueryWorkbenchEmptyState({ hasDatasources, onNavigate }: QueryWorkbenchEmptyStateProps) {
  return (
    <section className="wb-empty-state" aria-labelledby="wb-empty-title">
      <div className="wb-empty-icon" aria-hidden="true">
        {hasDatasources ? <SearchOutlined /> : <DatabaseOutlined />}
      </div>
      <span className="wb-empty-eyebrow">{hasDatasources ? "分析就绪" : "尚未连接数据"}</span>
      <h2 id="wb-empty-title">{hasDatasources ? "开始一次分析" : "连接数据源"}</h2>
      <p>
        {hasDatasources
          ? "在上方输入要回答的业务问题。"
          : "建立只读连接后即可开始查询。"}
      </p>
      {!hasDatasources ? <div className="wb-empty-actions">
        <Button
          type="primary"
          icon={<DatabaseOutlined />}
          onClick={() => onNavigate?.("datasource")}
        >
          添加数据源
        </Button>
      </div> : null}
    </section>
  );
}
