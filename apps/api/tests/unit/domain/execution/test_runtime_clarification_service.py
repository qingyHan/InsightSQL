"""运行时澄清策略测试。

覆盖空结果、业务对象选项、语法修复停滞和 fallback 澄清问题构建。"""

from app.domain.execution.runtime_clarification_policy import RuntimeClarificationService
from app.models.enums import ExecutionErrorType
from app.models.schemas import (
    ExecutionResult,
    FilterCondition,
    SemanticConfig,
    SemanticDimensionDefinition,
    SemanticMetricDefinition,
    StructuredQueryRequest,
)


def _semantic_config() -> SemanticConfig:
    return SemanticConfig(
        default_entity_table="sales_orders",
        metrics=[
            SemanticMetricDefinition(
                name="营收",
                expression="SUM(order_amount)",
                source_table="sales_orders",
            ),
            SemanticMetricDefinition(
                name="客单价",
                expression="AVG(order_amount)",
                source_table="sales_orders",
            ),
            SemanticMetricDefinition(
                name="库存",
                expression="SUM(stock_qty)",
                source_table="products",
            ),
        ],
        dimensions=[
            SemanticDimensionDefinition(
                name="门店",
                source_table="sales_orders",
                column="store_name",
            ),
            SemanticDimensionDefinition(
                name="品类",
                source_table="products",
                column="category",
            ),
        ],
    )


def test_runtime_clarification_service_asks_time_range_for_empty_result() -> None:
    questions = RuntimeClarificationService().build_questions(
        StructuredQueryRequest(metrics=["营收"]),
        _semantic_config(),
        {},
        ExecutionResult(status="failed", error_type=ExecutionErrorType.EMPTY_RESULT),
        [],
    )

    assert [question.key for question in questions] == ["time_range"]
    assert "最近30天" in questions[0].options


def test_runtime_clarification_service_uses_grounding_for_business_object_options() -> None:
    questions = RuntimeClarificationService().build_questions(
        StructuredQueryRequest(business_object="sales_orders", metrics=["营收"]),
        _semantic_config(),
        {"candidate_tables": [{"name": "sales_orders"}, {"name": "products"}]},
        ExecutionResult(status="failed", error_type=ExecutionErrorType.UNREASONABLE_RESULT),
        [{"trigger": "runtime", "categories": ["join_path"]}],
    )

    assert questions[0].key == "business_object"
    assert questions[0].options == ["sales_orders", "products"]


def test_runtime_clarification_service_builds_filter_question_for_syntax_repair_stall() -> None:
    questions = RuntimeClarificationService().build_questions(
        StructuredQueryRequest(
            metrics=["营收"],
            filters=[FilterCondition(dimension_name="门店", value="A店")],
        ),
        _semantic_config(),
        {},
        ExecutionResult(status="failed", error_type=ExecutionErrorType.SYNTAX_ERROR),
        [{"trigger": "runtime", "categories": ["filter_relaxation"]}],
    )

    assert [question.key for question in questions] == ["filter"]
    assert "移除所有过滤条件" in questions[0].options


def test_runtime_clarification_service_falls_back_to_simplify_for_syntax_error() -> None:
    questions = RuntimeClarificationService().build_questions(
        StructuredQueryRequest(metrics=["营收"], dimensions=["门店"]),
        _semantic_config(),
        {},
        ExecutionResult(status="failed", error_type=ExecutionErrorType.SYNTAX_ERROR),
        [],
    )

    assert [question.key for question in questions] == ["simplify"]
    assert "仅按 门店 分析" in questions[0].options
