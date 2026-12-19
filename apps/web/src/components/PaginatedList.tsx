import { List } from "antd";
import type { ListProps, PaginationProps } from "antd";
import { useMemo, useState } from "react";

interface PaginatedListProps<T> extends ListProps<T> {
  /** 超过此数量时自动启用分页，默认 50 */
  paginationThreshold?: number;
}

/** 对大数据集自动启用分页的 List 包装器，减少 DOM 节点以提升滚动性能。 */
export function PaginatedList<T>(props: PaginatedListProps<T>) {
  const { dataSource, pagination, paginationThreshold = 50, ...restProps } = props;
  const [currentPage, setCurrentPage] = useState(1);

  const shouldPaginate = useMemo(() => {
    if (!dataSource || !Array.isArray(dataSource)) return false;
    return dataSource.length > paginationThreshold;
  }, [dataSource, paginationThreshold]);

  const paginationConfig = useMemo(() => {
    if (!shouldPaginate) return false;

    return {
      pageSize: 20,
      current: currentPage,
      onChange: (page: number) => setCurrentPage(page),
      showSizeChanger: true,
      pageSizeOptions: ["10", "20", "50", "100"],
      total: Array.isArray(dataSource) ? dataSource.length : 0,
      ...(typeof pagination === "object" ? pagination : {}),
    } as PaginationProps;
  }, [shouldPaginate, currentPage, dataSource, pagination]);

  return (
    <List
      {...restProps}
      dataSource={dataSource}
      pagination={paginationConfig}
    />
  );
}
