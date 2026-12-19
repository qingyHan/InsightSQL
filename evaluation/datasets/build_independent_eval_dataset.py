from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def _case(
    case_id: str,
    question: str,
    *,
    intent: str,
    metrics: list[str],
    dimensions: list[str],
    complexity: str,
    tags: list[str],
    reference_sql: str | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "id": case_id,
        "question": question,
        "execute": True,
        "expected": {
            "intent_type": intent,
            "metrics": metrics,
            "dimensions": dimensions,
            "requires_clarification": False,
            "strategy": "single_sql" if complexity in {"simple", "medium"} else "multi_step",
        },
        "metadata": {
            "complexity": complexity,
            "tags": tags,
            "source": "independent_eval_current",
        },
    }
    if reference_sql:
        payload["reference_sql"] = reference_sql
    return payload


def build_dataset() -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    idx = 1

    simple_templates = [
        (
            "上个月每家店总共赚了多少",
            "overview",
            ["营收"],
            ["门店"],
            "SELECT store_name AS 门店, SUM(order_amount) AS 营收 FROM sales_orders GROUP BY store_name ORDER BY 营收 DESC LIMIT 200",
        ),
        (
            "最近30天按品类看收入",
            "overview",
            ["营收"],
            ["品类"],
            "SELECT category_name AS 品类, SUM(order_amount) AS 营收 FROM sales_orders GROUP BY category_name ORDER BY 营收 DESC LIMIT 200",
        ),
        (
            "今年不同渠道卖了多少钱",
            "overview",
            ["营收"],
            ["渠道"],
            "SELECT channel_name AS 渠道, SUM(order_amount) AS 营收 FROM sales_orders GROUP BY channel_name ORDER BY 营收 DESC LIMIT 200",
        ),
        (
            "最近30天会员和新客的毛利",
            "overview",
            ["毛利"],
            ["客户等级"],
            "SELECT customer_level AS 客户等级, SUM(gross_profit) AS 毛利 FROM sales_orders GROUP BY customer_level ORDER BY 毛利 DESC LIMIT 200",
        ),
        (
            "哪个门店最近30天卖得最好",
            "ranking",
            ["营收"],
            ["门店"],
            "SELECT store_name AS 门店, SUM(order_amount) AS 营收 FROM sales_orders GROUP BY store_name ORDER BY 营收 DESC LIMIT 200",
        ),
        (
            "上个月哪个品类最赚钱",
            "ranking",
            ["毛利"],
            ["品类"],
            "SELECT category_name AS 品类, SUM(gross_profit) AS 毛利 FROM sales_orders GROUP BY category_name ORDER BY 毛利 DESC LIMIT 200",
        ),
        (
            "上个月门店层面的毛利分布",
            "overview",
            ["毛利"],
            ["门店"],
            "SELECT store_name AS 门店, SUM(gross_profit) AS 毛利 FROM sales_orders GROUP BY store_name ORDER BY 毛利 DESC LIMIT 200",
        ),
        (
            "最近30天按渠道统计毛利",
            "overview",
            ["毛利"],
            ["渠道"],
            "SELECT channel_name AS 渠道, SUM(gross_profit) AS 毛利 FROM sales_orders GROUP BY channel_name ORDER BY 毛利 DESC LIMIT 200",
        ),
        (
            "今年客户等级对应的营收",
            "overview",
            ["营收"],
            ["客户等级"],
            "SELECT customer_level AS 客户等级, SUM(order_amount) AS 营收 FROM sales_orders GROUP BY customer_level ORDER BY 营收 DESC LIMIT 200",
        ),
        (
            "最近30天各品类的销售额排行",
            "ranking",
            ["营收"],
            ["品类"],
            "SELECT category_name AS 品类, SUM(order_amount) AS 营收 FROM sales_orders GROUP BY category_name ORDER BY 营收 DESC LIMIT 200",
        ),
    ]
    for question, intent, metrics, dimensions, sql in simple_templates:
        cases.append(
            _case(
                f"ind_simple_{idx:03d}",
                question,
                intent=intent,
                metrics=metrics,
                dimensions=dimensions,
                complexity="simple",
                tags=["baseline", "explicit"],
                reference_sql=sql,
            )
        )
        idx += 1

    medium_questions = [
        ("上个月每家店到底挣了多少钱", "overview", ["营收"], ["门店"], ["synonym"]),
        ("最近30天哪个渠道最能带来收入", "ranking", ["营收"], ["渠道"], ["synonym"]),
        ("按门店看最近30天利润表现", "overview", ["毛利"], ["门店"], ["paraphrase"]),
        ("今年品类维度的挣钱能力", "overview", ["毛利"], ["品类"], ["paraphrase"]),
        ("最近30天各等级客户贡献了多少销售额", "overview", ["营收"], ["客户等级"], ["paraphrase"]),
        ("门店这一个月谁在拖后腿", "anomaly", ["营收"], ["门店"], ["ambiguity"]),
        ("哪个品类最近30天有点不对劲", "anomaly", ["营收"], ["品类"], ["ambiguity"]),
        ("渠道侧上个月哪里掉得厉害", "anomaly", ["营收"], ["渠道"], ["ambiguity"]),
        ("最近30天门店收入高低顺序", "ranking", ["营收"], ["门店"], ["spoken"]),
        ("上个月客户等级利润高低排一下", "ranking", ["毛利"], ["客户等级"], ["spoken"]),
        ("看下这段时间各门店卖货情况", "overview", ["营收"], ["门店"], ["spoken"]),
        ("最近30天按品类拆开看毛利", "overview", ["毛利"], ["品类"], ["spoken"]),
        ("按渠道拆分最近30天销售", "overview", ["营收"], ["渠道"], ["spoken"]),
        ("会员和新客最近30天谁更值钱", "ranking", ["营收"], ["客户等级"], ["spoken"]),
        ("门店层面最近30天利润排行", "ranking", ["毛利"], ["门店"], ["spoken"]),
        ("各门店最近30天表现怎么样", "overview", ["营收"], ["门店"], ["ambiguity"]),
        ("各品类最近30天表现怎么样", "overview", ["营收"], ["品类"], ["ambiguity"]),
        ("最近30天渠道表现如何", "overview", ["营收"], ["渠道"], ["ambiguity"]),
        ("客户层最近30天表现如何", "overview", ["营收"], ["客户等级"], ["ambiguity"]),
        ("上个月门店利润有没有异常", "anomaly", ["毛利"], ["门店"], ["anomaly"]),
        ("上个月品类利润有没有异常", "anomaly", ["毛利"], ["品类"], ["anomaly"]),
        ("最近30天渠道利润有没有异常", "anomaly", ["毛利"], ["渠道"], ["anomaly"]),
        ("最近30天客户等级利润有没有异常", "anomaly", ["毛利"], ["客户等级"], ["anomaly"]),
        (
            "最近30天门店和品类一起看营收",
            "overview",
            ["营收"],
            ["门店", "品类"],
            ["multi_dimension"],
        ),
        (
            "最近30天门店和渠道一起看毛利",
            "overview",
            ["毛利"],
            ["门店", "渠道"],
            ["multi_dimension"],
        ),
    ]
    for question, intent, metrics, dimensions, tags in medium_questions:
        cases.append(
            _case(
                f"ind_medium_{idx:03d}",
                question,
                intent=intent,
                metrics=metrics,
                dimensions=dimensions,
                complexity="medium",
                tags=tags,
            )
        )
        idx += 1

    complex_questions = [
        ("为什么华东门店上个月业绩下滑", "reason", ["营收"], ["门店"], ["reasoning", "context"]),
        (
            "最近30天各门店营收差异主要由哪些品类贡献",
            "reason",
            ["营收"],
            ["门店", "品类"],
            ["multi_step", "contribution"],
        ),
        (
            "上个月门店营收下降最多的是谁并给出原因",
            "reason",
            ["营收"],
            ["门店"],
            ["multi_step", "anomaly"],
        ),
        (
            "最近30天品类里营收占比最高的前三个门店",
            "ranking",
            ["营收"],
            ["品类", "门店"],
            ["topn", "window"],
        ),
        ("按渠道看最近30天营收变化原因", "reason", ["营收"], ["渠道"], ["reasoning"]),
        ("哪些客户等级导致最近30天毛利下降", "reason", ["毛利"], ["客户等级"], ["reasoning"]),
        ("最近30天每个门店中营收最高的品类", "ranking", ["营收"], ["门店", "品类"], ["window"]),
        (
            "上个月门店和渠道双维度的营收贡献差异",
            "reason",
            ["营收"],
            ["门店", "渠道"],
            ["multi_step"],
        ),
        (
            "最近30天毛利异常主要集中在哪些品类和门店",
            "anomaly",
            ["毛利"],
            ["品类", "门店"],
            ["multi_step"],
        ),
        (
            "按客户等级看各门店上个月营收下滑原因",
            "reason",
            ["营收"],
            ["客户等级", "门店"],
            ["multi_step"],
        ),
        ("最近30天哪个渠道拉低了门店整体毛利", "reason", ["毛利"], ["渠道", "门店"], ["reasoning"]),
        (
            "上个月门店营收与去年同期相比变化最大的是谁",
            "anomaly",
            ["营收"],
            ["门店"],
            ["comparison", "time_shift"],
        ),
        (
            "最近30天品类毛利贡献结构是否发生变化",
            "trend",
            ["毛利"],
            ["品类"],
            ["trend", "composition"],
        ),
        (
            "门店营收前3名在不同渠道的分布",
            "ranking",
            ["营收"],
            ["门店", "渠道"],
            ["topn", "multi_step"],
        ),
        (
            "最近30天如果看门店表现，哪些品类是主要拖累",
            "reason",
            ["营收"],
            ["门店", "品类"],
            ["reasoning", "multi_step"],
        ),
    ]
    for question, intent, metrics, dimensions, tags in complex_questions:
        cases.append(
            _case(
                f"ind_complex_{idx:03d}",
                question,
                intent=intent,
                metrics=metrics,
                dimensions=dimensions,
                complexity="complex",
                tags=tags,
            )
        )
        idx += 1

    return cases


def main() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    output_path = repo_root / "configs" / "evaluation" / "independent_eval_current.json"
    cases = build_dataset()
    payload = {
        "name": "independent_eval_current",
        "description": "Independent colloquial Chinese evaluation set for heuristic vs model-backed comparison.",
        "case_count": len(cases),
        "distribution": {"simple": 10, "medium": 25, "complex": 15},
        "cases": cases,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {"output": str(output_path), "case_count": len(cases)}, ensure_ascii=False, indent=2
        )
    )


if __name__ == "__main__":
    main()
