from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.core.config import get_settings


def _detect_project_root(current_file: Path) -> Path:
    for candidate in (current_file.parent, *current_file.parents):
        if (candidate / "apps" / "api" / "app").exists() and (
            candidate / "configs" / "examples"
        ).exists():
            return candidate
    for candidate in (current_file.parent, *current_file.parents):
        if (candidate / "backend" / "app").exists() and (
            candidate / "configs" / "examples"
        ).exists():
            return candidate
    for candidate in (current_file.parent, *current_file.parents):
        if (candidate / "app").exists() and (candidate / "configs" / "examples").exists():
            return candidate
    return current_file.parents[3]


class FewShotService:
    _CONCEPT_GROUPS: dict[str, set[str]] = {
        "revenue": {"营收", "收入", "销售额", "销售", "revenue"},
        "profit": {"利润", "毛利", "净利", "profit", "margin"},
        "orders": {"订单", "订单数", "成交", "order"},
        "unit_price": {"客单价", "均价", "平均消费"},
        "store": {"门店", "店铺", "网点", "店"},
        "category": {"品类", "类别", "分类", "category"},
        "channel": {"渠道", "通道", "channel"},
        "year_over_year": {"同比", "去年同期", "year_over_year"},
        "period_over_period": {"环比", "上期", "period_over_period"},
        "trend": {"趋势", "走势", "变化", "trend"},
        "ranking": {"排名", "排行", "top", "ranking"},
        "anomaly": {"异常", "风险", "波动", "anomaly", "拖后腿", "掉得厉害"},
        "reason": {"原因", "归因", "为什么", "reason", "差异"},
    }

    def __init__(self, *, include_evaluation_examples: bool | None = None) -> None:
        project_root = _detect_project_root(Path(__file__).resolve())
        self.base_dir = project_root / "configs" / "examples"
        self.evaluation_dir = project_root / "configs" / "evaluation"
        self.include_evaluation_examples = (
            get_settings().enable_evaluation_few_shot_examples
            if include_evaluation_examples is None
            else include_evaluation_examples
        )

    def select(
        self,
        stage: str,
        question: str,
        *,
        intent: str | None = None,
        semantic_hints: dict[str, Any] | None = None,
        max_examples: int = 3,
    ) -> list[dict[str, Any]]:
        examples = [*self._load_examples(stage)]
        if self.include_evaluation_examples:
            examples.extend(self._load_reviewed_examples(stage))
        if not examples:
            return []

        query_signature = self._build_query_signature(
            question,
            intent=intent,
            semantic_hints=semantic_hints,
        )
        has_structured_signal = self._has_structured_signal(query_signature)
        recall_pool = self._semantic_recall_pool(
            examples,
            question,
            query_signature,
            max_examples=max_examples,
            require_semantic=has_structured_signal,
        )
        scored = []
        for item in recall_pool:
            semantic_score = self._semantic_recall_score(
                item, question, query_signature=query_signature
            )
            rerank_score = self._rerank_score(item, question, query_signature=query_signature)
            if has_structured_signal:
                # 含有语义主链信号时，语义召回占主导、词法重排只做细化；避免纯字面匹配抢占。
                weighted_score = semantic_score * 2.4 + rerank_score * 0.9
            else:
                # 没有语义结构信号时，保留原有“更接近字面的示例”兜底能力。
                weighted_score = semantic_score + rerank_score
            scored.append((weighted_score, item))
        scored.sort(key=lambda pair: pair[0], reverse=True)
        selected = [item for score, item in scored if score > 0]
        if not selected:
            selected = [item for _, item in scored]
        return selected[:max_examples]

    @lru_cache(maxsize=8)
    def _load_examples(self, stage: str) -> list[dict[str, Any]]:
        path = self.base_dir / f"{stage}.json"
        if not path.exists():
            return []
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, list):
            return []
        return [item for item in payload if isinstance(item, dict)]

    def _semantic_recall_pool(
        self,
        examples: list[dict[str, Any]],
        question: str,
        query_signature: dict[str, Any],
        *,
        max_examples: int,
        require_semantic: bool,
    ) -> list[dict[str, Any]]:
        if not require_semantic:
            return examples
        recall_candidates = [
            (self._semantic_recall_score(item, question, query_signature=query_signature), item)
            for item in examples
        ]
        recall_candidates.sort(key=lambda pair: pair[0], reverse=True)
        positive_matches = [item for score, item in recall_candidates if score > 0]
        if positive_matches:
            pool_size = min(len(positive_matches), max(max_examples * 4, max_examples))
            return positive_matches[:pool_size]
        return examples

    def _semantic_recall_score(
        self,
        example: dict[str, Any],
        question: str,
        *,
        query_signature: dict[str, Any],
    ) -> float:
        example_signature = self._build_example_signature(example)
        score = 0.0
        example_question = str(example.get("question", ""))
        if example_question and example_question == question:
            score += 12.0

        if query_signature["intent"] and query_signature["intent"] == example_signature["intent"]:
            score += 6.0

        metric_overlap = len(query_signature["metrics"] & example_signature["metrics"])
        dimension_overlap = len(query_signature["dimensions"] & example_signature["dimensions"])
        partition_overlap = len(
            query_signature["partition_dimensions"] & example_signature["partition_dimensions"]
        )
        business_object_overlap = len(
            query_signature["business_objects"] & example_signature["business_objects"]
        )
        filter_dimension_overlap = len(
            query_signature["filter_dimensions"] & example_signature["filter_dimensions"]
        )
        metric_filter_overlap = len(
            query_signature["metric_filter_metrics"] & example_signature["metric_filter_metrics"]
        )
        score += metric_overlap * (8.0 if query_signature["has_metric_hints"] else 5.0)
        score += dimension_overlap * (5.0 if query_signature["has_dimension_hints"] else 4.0)
        score += partition_overlap * 3.5
        score += business_object_overlap * (
            4.0 if query_signature["has_business_object_hints"] else 3.0
        )
        score += filter_dimension_overlap * 2.5
        score += metric_filter_overlap * 3.0
        if (
            query_signature["comparison_basis"]
            and query_signature["comparison_basis"] == example_signature["comparison_basis"]
        ):
            score += 4.0
        if (
            query_signature["aggregation_mode"]
            and query_signature["aggregation_mode"] == example_signature["aggregation_mode"]
        ):
            score += 3.0
        if (
            query_signature["ranking_window_function"]
            and query_signature["ranking_window_function"]
            == example_signature["ranking_window_function"]
        ):
            score += 3.0
        if (
            query_signature["drilldown_target"]
            and query_signature["drilldown_target"] == example_signature["drilldown_target"]
        ):
            score += 2.0
        if (
            query_signature["time_signature"]
            and query_signature["time_signature"] == example_signature["time_signature"]
        ):
            score += 3.0
        elif query_signature["time_signature"] and example_signature["time_signature"]:
            score += 1.0
        if (
            query_signature["has_metric_hints"]
            and query_signature["metrics"]
            and example_signature["metrics"]
            and metric_overlap == 0
        ):
            score -= 3.0
        if (
            query_signature["has_business_object_hints"]
            and query_signature["business_objects"]
            and example_signature["business_objects"]
            and business_object_overlap == 0
        ):
            score -= 2.0
        # 语义召回阶段尽量不依赖字面交集；概念层只做弱补充。
        if not self._has_structured_signal(query_signature):
            concept_weight = 1.0
            score += (
                len(query_signature["concepts"] & example_signature["concepts"]) * concept_weight
            )
            score += (
                self._char_ngram_similarity(query_signature["ngrams"], example_signature["ngrams"])
                * 1.2
            )

        if example.get("source") == "reviewed_holdout":
            score += 1.0
        return score

    def _rerank_score(
        self,
        example: dict[str, Any],
        question: str,
        *,
        query_signature: dict[str, Any],
    ) -> float:
        score = 0.0
        example_question = str(example.get("question", ""))
        if example_question and example_question == question:
            score += 10

        example_signature = self._build_example_signature(example)
        if query_signature["intent"] and query_signature["intent"] == example_signature["intent"]:
            score += 4

        question_terms = query_signature["terms"]
        example_terms = self._extract_terms(example_question)
        has_structured_signal = self._has_structured_signal(query_signature)
        lexical_weight = 0.9 if has_structured_signal else 2.0
        concept_weight = 0.5 if has_structured_signal else 1.5
        # 直接交集匹配（语义主导场景下降权）
        score += len(question_terms & example_terms) * lexical_weight
        # 概念层扩展匹配
        score += self._concept_overlap_score(question_terms, example_terms) * concept_weight

        if not has_structured_signal:
            metric_overlap = len(query_signature["metrics"] & example_signature["metrics"])
            dimension_overlap = len(query_signature["dimensions"] & example_signature["dimensions"])
            partition_overlap = len(
                query_signature["partition_dimensions"] & example_signature["partition_dimensions"]
            )
            business_object_overlap = len(
                query_signature["business_objects"] & example_signature["business_objects"]
            )
            filter_dimension_overlap = len(
                query_signature["filter_dimensions"] & example_signature["filter_dimensions"]
            )
            metric_filter_overlap = len(
                query_signature["metric_filter_metrics"]
                & example_signature["metric_filter_metrics"]
            )
            score += metric_overlap * (6 if query_signature["has_metric_hints"] else 3)
            score += dimension_overlap * (3 if query_signature["has_dimension_hints"] else 2)
            score += partition_overlap * 2
            score += business_object_overlap * (
                3 if query_signature["has_business_object_hints"] else 2
            )
            score += filter_dimension_overlap * 2
            score += metric_filter_overlap * 2
            if (
                query_signature["comparison_basis"]
                and query_signature["comparison_basis"] == example_signature["comparison_basis"]
            ):
                score += 3
            if (
                query_signature["aggregation_mode"]
                and query_signature["aggregation_mode"] == example_signature["aggregation_mode"]
            ):
                score += 2
            if (
                query_signature["ranking_window_function"]
                and query_signature["ranking_window_function"]
                == example_signature["ranking_window_function"]
            ):
                score += 2
            if (
                query_signature["drilldown_target"]
                and query_signature["drilldown_target"] == example_signature["drilldown_target"]
            ):
                score += 1
            if (
                query_signature["time_signature"]
                and query_signature["time_signature"] == example_signature["time_signature"]
            ):
                score += 2
            elif query_signature["time_signature"] and example_signature["time_signature"]:
                score += 1
            if (
                query_signature["has_metric_hints"]
                and query_signature["metrics"]
                and example_signature["metrics"]
                and metric_overlap == 0
            ):
                score -= 2
            if (
                query_signature["has_business_object_hints"]
                and query_signature["business_objects"]
                and example_signature["business_objects"]
                and business_object_overlap == 0
            ):
                score -= 1
        else:
            # 语义主导场景只保留轻量文本特征；语义字段交由前面语义召回分层处理。
            score += 1 if example.get("source") == "reviewed_holdout" else 0

        keywords = example.get("keywords")
        if isinstance(keywords, list):
            score += sum(
                1 for keyword in keywords if isinstance(keyword, str) and keyword in question
            )
        if example.get("source") == "reviewed_holdout" and not has_structured_signal:
            score += 2

        # 长度相似性：问题长度越接近，越可能是同类问题
        if example_question:
            length_ratio = min(len(question), len(example_question)) / max(
                len(question), len(example_question), 1
            )
            if length_ratio > 0.5:
                score += 1

        return score

    def _has_structured_signal(self, query_signature: dict[str, Any]) -> bool:
        return bool(
            query_signature["has_metric_hints"]
            or query_signature["has_dimension_hints"]
            or query_signature["has_business_object_hints"]
            or query_signature.get("comparison_basis")
            or query_signature.get("aggregation_mode")
            or query_signature.get("ranking_window_function")
            or query_signature.get("time_signature")
        )

    @lru_cache(maxsize=8)
    def _load_reviewed_examples(self, stage: str) -> list[dict[str, Any]]:
        if stage != "understanding":
            return []
        examples: list[dict[str, Any]] = []
        for filename in (
            "real_holdout_candidates.reviewed.json",
            "demo_enterprise_holdout_candidates.reviewed.json",
        ):
            path = self.evaluation_dir / filename
            if not path.exists():
                continue
            payload = json.loads(path.read_text(encoding="utf-8"))
            candidates = payload.get("candidates", []) if isinstance(payload, dict) else []
            if not isinstance(candidates, list):
                continue
            for candidate in candidates:
                if not isinstance(candidate, dict):
                    continue
                if candidate.get("review_status") != "approved":
                    continue
                if candidate.get("privacy_review_status") not in {None, "approved"}:
                    continue
                target_ir = candidate.get("target_ir", {})
                if not isinstance(target_ir, dict) or not target_ir:
                    fallback_ir = candidate.get("expected_ir_stub", {})
                    target_ir = fallback_ir if isinstance(fallback_ir, dict) else {}
                metrics = [item for item in target_ir.get("metrics", []) if isinstance(item, str)]
                dimensions = [
                    item for item in target_ir.get("dimensions", []) if isinstance(item, str)
                ]
                question = candidate.get("question_redacted") or candidate.get("question")
                if not isinstance(question, str) or not question.strip():
                    continue
                examples.append(
                    {
                        "id": candidate.get("candidate_id"),
                        "source": "reviewed_holdout",
                        "source_file": filename,
                        "intent": target_ir.get("intent_type"),
                        "question": question,
                        "keywords": [*metrics, *dimensions, str(target_ir.get("intent_type", ""))],
                        "expected_output": target_ir,
                        "review_status": candidate.get("review_status"),
                        "privacy_review_status": candidate.get("privacy_review_status"),
                    }
                )
        return examples

    def _concept_overlap_score(self, terms_a: set[str], terms_b: set[str]) -> int:
        """计算两组词通过概念组间接匹配的分数。"""
        score = 0
        for group in self._CONCEPT_GROUPS.values():
            a_hit = bool(terms_a & group)
            b_hit = bool(terms_b & group)
            if a_hit and b_hit and not (terms_a & terms_b & group):
                score += 1
        return score

    def _build_query_signature(
        self,
        question: str,
        *,
        intent: str | None,
        semantic_hints: dict[str, Any] | None,
    ) -> dict[str, Any]:
        semantic_hints = semantic_hints if isinstance(semantic_hints, dict) else {}
        terms = self._extract_terms(question)
        return {
            "intent": self._normalize_scalar(
                semantic_hints.get("intent") or semantic_hints.get("intent_type") or intent
            ),
            "metrics": self._coerce_string_set(semantic_hints.get("metrics")),
            "dimensions": self._coerce_string_set(semantic_hints.get("dimensions")),
            "partition_dimensions": self._coerce_string_set(
                semantic_hints.get("partition_dimensions")
            ),
            "business_objects": self._coerce_string_set(
                [semantic_hints.get("business_object")]
                if semantic_hints.get("business_object")
                else []
            ),
            "filter_dimensions": self._extract_filter_dimension_names(
                semantic_hints.get("filters")
            ),
            "metric_filter_metrics": self._extract_metric_filter_metric_names(
                semantic_hints.get("metric_filters")
            ),
            "comparison_basis": self._normalize_scalar(semantic_hints.get("comparison_basis")),
            "aggregation_mode": self._normalize_scalar(semantic_hints.get("aggregation_mode")),
            "ranking_window_function": self._normalize_scalar(
                semantic_hints.get("ranking_window_function")
            ),
            "drilldown_target": self._normalize_scalar(semantic_hints.get("drilldown_target")),
            "time_signature": self._normalize_time_signature(semantic_hints.get("time_range")),
            "has_metric_hints": bool(self._coerce_string_set(semantic_hints.get("metrics"))),
            "has_dimension_hints": bool(self._coerce_string_set(semantic_hints.get("dimensions"))),
            "has_business_object_hints": bool(semantic_hints.get("business_object")),
            "terms": terms,
            "concepts": self._extract_concepts(terms),
            "ngrams": self._char_ngrams(question),
        }

    def _build_example_signature(self, example: dict[str, Any]) -> dict[str, Any]:
        expected_output = example.get("expected_output", {})
        if not isinstance(expected_output, dict):
            expected_output = {}
        question = str(example.get("question", ""))
        terms = self._extract_terms(question)
        return {
            "intent": self._normalize_scalar(
                example.get("intent")
                or expected_output.get("intent")
                or expected_output.get("intent_type")
            ),
            "metrics": self._coerce_string_set(expected_output.get("metrics")),
            "dimensions": self._coerce_string_set(expected_output.get("dimensions")),
            "partition_dimensions": self._coerce_string_set(
                expected_output.get("partition_dimensions")
            ),
            "business_objects": self._coerce_string_set(
                [expected_output.get("business_object")]
                if expected_output.get("business_object")
                else []
            ),
            "filter_dimensions": self._extract_filter_dimension_names(
                expected_output.get("filters")
            ),
            "metric_filter_metrics": self._extract_metric_filter_metric_names(
                expected_output.get("metric_filters")
            ),
            "comparison_basis": self._normalize_scalar(expected_output.get("comparison_basis")),
            "aggregation_mode": self._normalize_scalar(expected_output.get("aggregation_mode")),
            "ranking_window_function": self._normalize_scalar(
                expected_output.get("ranking_window_function")
            ),
            "drilldown_target": self._normalize_scalar(expected_output.get("drilldown_target")),
            "time_signature": self._normalize_time_signature(expected_output.get("time_range")),
            "terms": terms,
            "concepts": self._extract_concepts(
                terms | self._coerce_string_set(example.get("keywords"))
            ),
            "ngrams": self._char_ngrams(question),
        }

    def _extract_concepts(self, terms: set[str]) -> set[str]:
        concepts: set[str] = set()
        for concept_name, vocabulary in self._CONCEPT_GROUPS.items():
            if terms & vocabulary:
                concepts.add(concept_name)
        return concepts

    def _coerce_string_set(self, value: Any) -> set[str]:
        if isinstance(value, str):
            normalized = self._normalize_scalar(value)
            return {normalized} if normalized else set()
        if isinstance(value, list):
            return {
                normalized
                for item in value
                for normalized in [self._normalize_scalar(item)]
                if normalized
            }
        return set()

    def _normalize_scalar(self, value: Any) -> str:
        if not isinstance(value, str):
            return ""
        return value.strip().lower()

    def _extract_filter_dimension_names(self, value: Any) -> set[str]:
        if not isinstance(value, list):
            return set()
        normalized: set[str] = set()
        for item in value:
            if not isinstance(item, dict):
                continue
            dimension_name = self._normalize_scalar(item.get("dimension_name"))
            if dimension_name:
                normalized.add(dimension_name)
        return normalized

    def _extract_metric_filter_metric_names(self, value: Any) -> set[str]:
        if not isinstance(value, list):
            return set()
        normalized: set[str] = set()
        for item in value:
            if not isinstance(item, dict):
                continue
            metric_name = self._normalize_scalar(item.get("metric_name"))
            if metric_name:
                normalized.add(metric_name)
        return normalized

    def _normalize_time_signature(self, value: Any) -> str:
        if isinstance(value, dict):
            start = self._normalize_scalar(value.get("start"))
            end = self._normalize_scalar(value.get("end"))
            if start and end:
                return f"{start}->{end}"
            mode = self._normalize_scalar(value.get("mode"))
            raw_value = value.get("value")
            if mode and raw_value not in {None, ""}:
                return f"{mode}:{raw_value}"
            if mode:
                return mode
            for key in ("text", "question", "phrase", "label"):
                text_value = self._normalize_scalar(value.get(key))
                if text_value:
                    return text_value
            return ""
        return self._normalize_scalar(value)

    def _char_ngrams(self, text: str, *, min_n: int = 2, max_n: int = 3) -> set[str]:
        normalized = re.sub(r"\s+", "", text.lower())
        if not normalized:
            return set()
        ngrams: set[str] = set()
        for size in range(min_n, max_n + 1):
            if len(normalized) < size:
                continue
            for index in range(len(normalized) - size + 1):
                ngrams.add(normalized[index : index + size])
        return ngrams or {normalized}

    def _char_ngram_similarity(self, terms_a: set[str], terms_b: set[str]) -> float:
        if not terms_a or not terms_b:
            return 0.0
        overlap = len(terms_a & terms_b)
        union = len(terms_a | terms_b)
        if union == 0:
            return 0.0
        return overlap / union

    def _extract_terms(self, text: str) -> set[str]:
        if not text:
            return set()
        # 提取英文标识符和中文 2-4 字词组（比 1-4 更精确）
        english_tokens = set(re.findall(r"[A-Za-z0-9_]+", text.lower()))
        chinese_tokens_2 = set(re.findall(r"[\u4e00-\u9fff]{2,4}", text))
        chinese_tokens_1 = set(re.findall(r"[\u4e00-\u9fff]", text))
        return english_tokens | chinese_tokens_2 | chinese_tokens_1
