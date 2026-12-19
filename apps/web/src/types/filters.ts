/** 查询条件与角色范围里共用的过滤算子与条件结构（从 `api.ts` 拆出以降低单文件体积）。 */

export type FilterOperator = "=" | "!=" | ">" | "<" | ">=" | "<=" | "LIKE" | "IN";

export interface RoleScopeFilterDefinition {
  dimension_name: string;
  operator: FilterOperator;
  value: unknown;
}

export interface FilterCondition {
  dimension_name: string;
  operator: FilterOperator;
  value: unknown;
}
