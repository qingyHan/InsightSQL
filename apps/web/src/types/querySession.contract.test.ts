// 前端契约测试：覆盖核心问数链路手写 DTO 与 OpenAPI 生成 schema 的一致性。
import { describe, expectTypeOf, it } from "vitest";

import type { components, PlanStep, QuerySession, StructuredQueryRequest } from "./api";

type GeneratedStructuredQueryRequest = components["schemas"]["StructuredQueryRequest"];
type GeneratedQuerySession = components["schemas"]["QuerySessionRead"];
type GeneratedPlanStep = components["schemas"]["PlanStep"];
type NullableBoundary<T> = Extract<T, null | undefined>;

describe("query session API hand-written type contracts", () => {
  it("keeps structured request metric filters and ranking order aligned with generated schemas", () => {
    expectTypeOf<StructuredQueryRequest["ranking_order"]>().toEqualTypeOf<
      GeneratedStructuredQueryRequest["ranking_order"]
    >();
    expectTypeOf<NonNullable<StructuredQueryRequest["metric_filters"]>[number]>().toEqualTypeOf<
      NonNullable<GeneratedStructuredQueryRequest["metric_filters"]>[number]
    >();
  });

  it("keeps query plan step metadata aligned with generated schemas", () => {
    expectTypeOf<PlanStep["metadata"]>().toEqualTypeOf<GeneratedPlanStep["metadata"]>();
  });

  it("keeps query session pipeline artifacts nullable like generated schemas", () => {
    expectTypeOf<NullableBoundary<QuerySession["structured_request"]>>().toEqualTypeOf<
      NullableBoundary<GeneratedQuerySession["structured_request"]>
    >();
    expectTypeOf<NullableBoundary<QuerySession["query_plan"]>>().toEqualTypeOf<
      NullableBoundary<GeneratedQuerySession["query_plan"]>
    >();
    expectTypeOf<NullableBoundary<QuerySession["sql_draft"]>>().toEqualTypeOf<
      NullableBoundary<GeneratedQuerySession["sql_draft"]>
    >();
    expectTypeOf<NullableBoundary<QuerySession["execution_result"]>>().toEqualTypeOf<
      NullableBoundary<GeneratedQuerySession["execution_result"]>
    >();
    expectTypeOf<NullableBoundary<QuerySession["insight_report"]>>().toEqualTypeOf<
      NullableBoundary<GeneratedQuerySession["insight_report"]>
    >();
  });
});
