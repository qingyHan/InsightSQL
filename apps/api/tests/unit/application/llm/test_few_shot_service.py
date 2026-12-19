"""llm application few-shot 选择测试。

覆盖按阶段、问题、语义提示和 reviewed holdout 签名召回 few-shot 示例。
不覆盖向量检索服务或远程模型调用质量。
"""

from app.application.llm.few_shot import FewShotService


def test_few_shot_service_selects_examples_by_stage_and_question() -> None:
    service = FewShotService()

    examples = service.select("understanding", "上个月各门店营收为什么有差异？", intent="reason", max_examples=2)

    assert len(examples) == 2
    assert examples[0]["intent"] == "reason"
    assert "门店" in examples[0]["question"]


def test_few_shot_service_returns_fallback_examples_for_unknown_question() -> None:
    service = FewShotService()

    examples = service.select("insight", "完全陌生的问题", intent="comparison", max_examples=1)

    assert len(examples) == 1
    assert examples[0]["id"]


def test_few_shot_service_prioritizes_semantic_hints_over_lexical_bias(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    service = FewShotService()
    examples = [
        {
            "id": "revenue_store_overview",
            "intent": "overview",
            "question": "上个月各门店营收怎么样？",
            "keywords": ["上个月", "门店", "营收"],
            "expected_output": {
                "intent": "overview",
                "metrics": ["营收"],
                "dimensions": ["门店"],
                "business_object": "vw_sales_order_item_enriched",
            },
        },
        {
            "id": "profit_store_overview",
            "intent": "overview",
            "question": "各门店利润怎么样？",
            "keywords": ["门店", "利润"],
            "expected_output": {
                "intent": "overview",
                "metrics": ["利润"],
                "dimensions": ["门店"],
                "business_object": "vw_sales_order_item_enriched",
            },
        },
    ]
    monkeypatch.setattr(service, "_load_examples", lambda stage: examples)
    monkeypatch.setattr(service, "_load_reviewed_examples", lambda stage: [])

    selected = service.select(
        "understanding",
        "上个月各门店表现如何？",
        intent="overview",
        semantic_hints={
            "intent_type": "overview",
            "metrics": ["利润"],
            "dimensions": ["门店"],
            "business_object": "vw_sales_order_item_enriched",
        },
        max_examples=1,
    )

    assert len(selected) == 1
    assert selected[0]["id"] == "profit_store_overview"


def test_few_shot_service_prioritizes_structured_planning_hints_over_lexical_similarity(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    service = FewShotService()
    examples = [
        {
            "id": "lexical_window_ranking",
            "intent": "ranking",
            "question": "上个月每个渠道营收前3名门店有哪些",
            "keywords": ["上个月", "渠道", "营收", "前3名"],
            "expected_output": {
                "intent": "ranking",
                "metrics": ["营收"],
                "dimensions": ["门店"],
                "business_object": "sales_orders",
                "partition_dimensions": ["渠道"],
                "ranking_window_function": "row_number",
                "time_range": {"start": "2026-03-01", "end": "2026-04-01"},
            },
        },
        {
            "id": "comparison_structured_match",
            "intent": "comparison",
            "question": "上个月各门店营收和去年同期相比怎么样",
            "keywords": ["上个月", "门店", "营收", "去年同期"],
            "expected_output": {
                "intent": "comparison",
                "metrics": ["营收"],
                "dimensions": ["门店"],
                "business_object": "sales_orders",
                "comparison_basis": "year_over_year",
                "filters": [{"dimension_name": "区域", "operator": "=", "value": "华北"}],
                "time_range": {"start": "2026-03-01", "end": "2026-04-01"},
            },
        },
    ]
    monkeypatch.setattr(service, "_load_examples", lambda stage: examples)
    monkeypatch.setattr(service, "_load_reviewed_examples", lambda stage: [])

    selected = service.select(
        "understanding",
        "上个月各门店营收表现怎么样？",
        intent="comparison",
        semantic_hints={
            "intent_type": "comparison",
            "metrics": ["营收"],
            "dimensions": ["门店"],
            "business_object": "sales_orders",
            "comparison_basis": "year_over_year",
            "filters": [{"dimension_name": "区域", "operator": "=", "value": "华北"}],
            "time_range": {"start": "2026-03-01", "end": "2026-04-01"},
        },
        max_examples=1,
    )

    assert len(selected) == 1
    assert selected[0]["id"] == "comparison_structured_match"


def test_few_shot_service_prioritizes_semantic_plan_hints_when_lexical_is_noisy(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    service = FewShotService()
    examples = [
        {
            "id": "lexical_only_match",
            "intent": "comparison",
            "question": "上个月各门店营收如何同比？",
            "keywords": ["门店", "营收", "同比", "上个月"],
            "expected_output": {
                "intent": "comparison",
                "metrics": ["毛利"],
                "dimensions": ["区域"],
                "business_object": "vw_sales_order_item_enriched",
                "comparison_basis": "period_over_period",
            },
        },
        {
            "id": "semantic_match",
            "intent": "comparison",
            "question": "同比口径下毛利分析",
            "keywords": ["同比", "毛利", "分析"],
            "expected_output": {
                "intent": "comparison",
                "metrics": ["毛利"],
                "dimensions": ["门店"],
                "business_object": "vw_sales_order_item_enriched",
                "comparison_basis": "year_over_year",
            },
        },
    ]
    monkeypatch.setattr(service, "_load_examples", lambda stage: examples)
    monkeypatch.setattr(service, "_load_reviewed_examples", lambda stage: [])

    selected = service.select(
        "understanding",
        "上个月各门店营收同比怎样？",
        intent="comparison",
        semantic_hints={
            "intent_type": "comparison",
            "metrics": ["毛利"],
            "dimensions": ["门店"],
            "business_object": "vw_sales_order_item_enriched",
            "comparison_basis": "year_over_year",
        },
        max_examples=1,
    )

    assert len(selected) == 1
    assert selected[0]["id"] == "semantic_match"


def test_few_shot_service_excludes_reviewed_holdout_examples_by_default(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    service = FewShotService()
    monkeypatch.setattr(service, "_load_examples", lambda stage: [])
    monkeypatch.setattr(
        service,
        "_load_reviewed_examples",
        lambda stage: [
            {
                "id": "reviewed_holdout_margin_yoy",
                "source": "reviewed_holdout",
                "intent": "comparison",
                "question": "门店毛利同比分析",
                "keywords": ["门店", "毛利", "同比"],
                "expected_output": {
                    "intent": "comparison",
                    "metrics": ["毛利"],
                    "dimensions": ["门店"],
                },
            }
        ],
    )

    selected = service.select(
        "understanding",
        "门店毛利同比分析",
        intent="comparison",
        max_examples=1,
    )

    assert selected == []


def test_few_shot_service_recalls_reviewed_holdout_examples_by_semantic_signature(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    service = FewShotService(include_evaluation_examples=True)
    examples = [
        {
            "id": "lexical_revenue_match",
            "intent": "comparison",
            "question": "上个月各门店营收同比表现如何？",
            "keywords": ["上个月", "门店", "营收", "同比"],
            "expected_output": {
                "intent": "comparison",
                "metrics": ["营收"],
                "dimensions": ["门店"],
                "business_object": "sales_orders",
                "comparison_basis": "year_over_year",
            },
        }
    ]
    reviewed_holdout_examples = [
        {
            "id": "reviewed_holdout_margin_yoy",
            "source": "reviewed_holdout",
            "intent": "comparison",
            "question": "门店毛利同比分析",
            "keywords": ["门店", "毛利", "同比"],
            "expected_output": {
                "intent": "comparison",
                "metrics": ["毛利"],
                "dimensions": ["门店"],
                "business_object": "vw_sales_order_item_enriched",
                "comparison_basis": "year_over_year",
            },
        }
    ]
    monkeypatch.setattr(service, "_load_examples", lambda stage: examples)
    monkeypatch.setattr(service, "_load_reviewed_examples", lambda stage: reviewed_holdout_examples)

    selected = service.select(
        "understanding",
        "上个月各门店营收同比怎样？",
        intent="comparison",
        semantic_hints={
            "intent_type": "comparison",
            "metrics": ["毛利"],
            "dimensions": ["门店"],
            "business_object": "vw_sales_order_item_enriched",
            "comparison_basis": "year_over_year",
        },
        max_examples=1,
    )

    assert len(selected) == 1
    assert selected[0]["id"] == "reviewed_holdout_margin_yoy"
    assert selected[0]["source"] == "reviewed_holdout"
