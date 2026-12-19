from __future__ import annotations

import csv
import io
import json
import re
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.application.datasource.metadata_profile import MetadataProfileService
from app.application.datasource.service import DatasourceService
from app.application.semantic.suggestion_service import SemanticSuggestionService
from app.models.semantic_schemas import (
    BusinessTermDefinition,
    DrilldownRuleDefinition,
    SemanticAnalysisTemplateRead,
    SemanticBootstrapRead,
    SemanticConfig,
    SemanticDimensionDefinition,
    SemanticMetricDefinition,
    SemanticRecommendedActionRead,
    TimeRuleDefinition,
)


class SemanticBootstrapService:
    INDUSTRY_TEMPLATES: dict[str, dict[str, Any]] = {
        "retail": {
            "label": "零售",
            "metrics": [
                {
                    "name": "营收",
                    "columns": ["order_amount", "sales_amount", "pay_amount", "gmv"],
                    "expr": "SUM({column})",
                    "synonyms": ["销售额", "营业额", "gmv"],
                },
                {
                    "name": "毛利",
                    "columns": ["gross_profit", "profit_amount"],
                    "expr": "SUM({column})",
                    "synonyms": ["利润", "毛利润"],
                },
                {
                    "name": "订单数",
                    "columns": ["order_id", "order_no"],
                    "expr": "COUNT(DISTINCT {column})",
                    "synonyms": ["订单量"],
                },
            ],
            "dimensions": [
                {"name": "门店", "columns": ["store_name", "shop_name"], "synonyms": ["店铺"]},
                {
                    "name": "品类",
                    "columns": ["category_name", "category"],
                    "synonyms": ["分类", "类目"],
                },
                {
                    "name": "渠道",
                    "columns": ["channel_name", "source_channel"],
                    "synonyms": ["来源渠道"],
                },
            ],
            "drilldown_rules": [
                {
                    "metric_name": "营收",
                    "dimensions": ["门店", "品类", "渠道"],
                    "description": "零售默认按门店到品类继续拆解",
                },
            ],
            "time_rules": [("上个月", "previous_month", None), ("最近30天", "recent_days", 30)],
            "starter_questions": [
                "最近30天各门店营收和毛利表现如何？",
                "上个月哪个品类营收下滑最明显？",
                "按渠道拆分后，订单数和客单价差异在哪里？",
            ],
            "analysis_templates": [
                {
                    "key": "retail_store_health",
                    "title": "门店经营健康检查",
                    "question": "最近30天各门店营收、毛利和客单价表现如何？",
                    "goal": "快速识别高风险门店，再继续下钻到品类和渠道。",
                },
                {
                    "key": "retail_category_gap",
                    "title": "品类结构波动",
                    "question": "上个月哪个品类营收和毛利率波动最大？",
                    "goal": "优先发现品类结构变化，再判断是否需要做库存和促销复盘。",
                },
            ],
        },
        "ecommerce": {
            "label": "电商",
            "metrics": [
                {
                    "name": "GMV",
                    "columns": ["pay_amount", "payment_amount", "order_amount", "gmv"],
                    "expr": "SUM({column})",
                    "synonyms": ["成交额", "支付金额", "销售额"],
                },
                {
                    "name": "订单数",
                    "columns": ["order_id", "order_no"],
                    "expr": "COUNT(DISTINCT {column})",
                    "synonyms": ["支付订单数"],
                },
                {
                    "name": "支付用户数",
                    "columns": ["buyer_id", "user_id", "customer_id"],
                    "expr": "COUNT(DISTINCT {column})",
                    "synonyms": ["购买用户数", "下单用户数"],
                },
            ],
            "dimensions": [
                {"name": "店铺", "columns": ["shop_name", "store_name"], "synonyms": ["门店"]},
                {
                    "name": "商品品类",
                    "columns": ["category_name", "item_category"],
                    "synonyms": ["类目", "品类"],
                },
                {
                    "name": "流量渠道",
                    "columns": ["traffic_source", "channel_name", "source"],
                    "synonyms": ["来源渠道"],
                },
            ],
            "drilldown_rules": [
                {
                    "metric_name": "GMV",
                    "dimensions": ["店铺", "商品品类", "流量渠道"],
                    "description": "电商默认按店铺到商品品类和渠道继续拆解",
                },
            ],
            "time_rules": [
                ("昨天", "recent_days", 1),
                ("最近7天", "recent_days", 7),
                ("最近30天", "recent_days", 30),
            ],
            "starter_questions": [
                "最近7天各店铺 GMV、订单数和支付用户数表现如何？",
                "最近30天哪个流量渠道的转化贡献下降最明显？",
                "按商品品类拆分后，GMV 和支付用户数差异在哪里？",
            ],
            "analysis_templates": [
                {
                    "key": "ecommerce_channel_mix",
                    "title": "渠道投放复盘",
                    "question": "最近30天各流量渠道的 GMV、订单数和支付用户数表现如何？",
                    "goal": "先看渠道贡献差异，再决定是否继续追问店铺或品类原因。",
                },
                {
                    "key": "ecommerce_shop_category",
                    "title": "店铺品类协同检查",
                    "question": "最近7天各店铺下主要商品品类的 GMV 结构如何？",
                    "goal": "帮助电商团队快速进入店铺 x 品类的常见经营分析视角。",
                },
            ],
        },
        "saas": {
            "label": "SaaS",
            "metrics": [
                {
                    "name": "MRR",
                    "columns": ["mrr", "mrr_amount", "recurring_revenue"],
                    "expr": "SUM({column})",
                    "synonyms": ["月经常性收入"],
                },
                {
                    "name": "ARR",
                    "columns": ["arr", "arr_amount", "annual_recurring_revenue"],
                    "expr": "SUM({column})",
                    "synonyms": ["年经常性收入"],
                },
                {
                    "name": "付费账户数",
                    "columns": ["account_id", "tenant_id", "workspace_id"],
                    "expr": "COUNT(DISTINCT {column})",
                    "synonyms": ["付费客户数", "客户数"],
                },
            ],
            "dimensions": [
                {
                    "name": "套餐",
                    "columns": ["plan_name", "package_name"],
                    "synonyms": ["版本", "订阅套餐"],
                },
                {
                    "name": "客户分层",
                    "columns": ["customer_tier", "account_tier", "segment_name"],
                    "synonyms": ["客户等级"],
                },
                {
                    "name": "区域",
                    "columns": ["region_name", "sales_region"],
                    "synonyms": ["销售区域"],
                },
            ],
            "drilldown_rules": [
                {
                    "metric_name": "MRR",
                    "dimensions": ["套餐", "客户分层", "区域"],
                    "description": "MRR 默认按套餐和客户分层继续拆解",
                },
            ],
            "time_rules": [
                ("本月", "current_month", None),
                ("上个月", "previous_month", None),
                ("最近90天", "recent_days", 90),
            ],
            "starter_questions": [
                "本月各套餐的 MRR 和付费账户数表现如何？",
                "最近90天哪个客户分层的 ARR 波动最大？",
                "按区域拆分后，MRR 与付费账户增长差异在哪里？",
            ],
            "analysis_templates": [
                {
                    "key": "saas_plan_growth",
                    "title": "套餐增长复盘",
                    "question": "本月各套餐的 MRR、ARR 和付费账户数表现如何？",
                    "goal": "帮助 SaaS 团队先看套餐结构，再决定是否继续拆到区域或客户分层。",
                },
                {
                    "key": "saas_segment_risk",
                    "title": "客户分层风险排查",
                    "question": "最近90天哪个客户分层的 MRR 和付费账户数变化最异常？",
                    "goal": "用于发现流失或升级停滞的高风险客户层级。",
                },
            ],
        },
    }
    COMMENT_ON_COLUMN_PATTERN = re.compile(
        r"COMMENT\s+ON\s+COLUMN\s+(?P<table>[\w\.]+)\.(?P<column>\w+)\s+IS\s+'(?P<comment>[^']+)'",
        re.IGNORECASE,
    )
    CREATE_TABLE_PATTERN = re.compile(
        r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?[`\"]?(?P<table>[\w\.]+)[`\"]?", re.IGNORECASE
    )
    COLUMN_COMMENT_PATTERN = re.compile(
        r"^\s*[`\"]?(?P<column>[A-Za-z_][\w]*)[`\"]?\s+[^,\n]*(?:COMMENT\s+'(?P<comment>[^']+)')?",
        re.IGNORECASE,
    )

    def __init__(self) -> None:
        self.datasource_service = DatasourceService()
        self.profile_service = MetadataProfileService()
        self.suggestion_service = SemanticSuggestionService()

    def build(
        self,
        db: Session,
        datasource_id: str,
        *,
        industry_template: str | None = None,
        dictionary_text: str | None = None,
    ) -> SemanticBootstrapRead:
        snapshot = self.datasource_service.latest_snapshot(db, datasource_id)
        profile = self.profile_service.build_profile(db, datasource_id)
        base = self.suggestion_service.build(db, datasource_id)
        config = base.suggested_config.model_copy(deep=True)
        template_summary = self._apply_template(
            config, snapshot.snapshot_json, profile, industry_template
        )
        dictionary_summary = self._apply_dictionary_text(
            config, snapshot.snapshot_json, profile, dictionary_text
        )
        lightweight_config = self._build_lightweight_starter_config(config)
        starter_questions = self._build_starter_questions(config, template_summary["key"])
        analysis_templates = self._build_analysis_templates(config, template_summary["key"])
        recommended_actions = self._build_recommended_actions(
            config,
            ready_for_first_query=bool(
                config.metrics and config.dimensions and config.default_entity_table
            ),
            lightweight_ready_for_first_query=bool(
                lightweight_config.metrics
                and lightweight_config.dimensions
                and lightweight_config.default_entity_table
            ),
            lightweight_business_term_count=len(lightweight_config.business_terms),
            lightweight_synonym_count=self._count_config_synonyms(lightweight_config),
            template_label=template_summary["label"],
            dictionary_entry_count=dictionary_summary["entry_count"],
        )
        notes = [
            "冷启动草案会先吸收字段画像建议，再尝试叠加行业模板和 DDL/数据字典提示，保存前仍建议人工复核。",
            *base.notes,
        ]
        if template_summary["applied"]:
            notes.append(
                f"已应用 {template_summary['label']} 模板，命中 {template_summary['metric_count']} 个指标候选和 {template_summary['dimension_count']} 个维度候选。"
            )
        if dictionary_summary["entry_count"] > 0:
            notes.append(
                f"已导入 {dictionary_summary['entry_count']} 条字段提示，新增或增强 {dictionary_summary['metric_count']} 个指标、{dictionary_summary['dimension_count']} 个维度。"
            )
        elif dictionary_text and dictionary_text.strip():
            notes.append(
                "检测到字典/DDL 文本输入，但未解析出有效字段提示，请检查输入格式和表字段名。"
            )
        notes.append(
            "同时已生成 lightweight starter config：去掉 synonym 和 business_terms，仅保留指标表达式、时间规则、敏感字段、权限和下钻规则，用于验证 LLM-first 主链在低词表依赖下是否已可问。"
        )
        lightweight_readiness_summary = {
            "config_metric_count": len(lightweight_config.metrics),
            "config_dimension_count": len(lightweight_config.dimensions),
            "business_term_count": len(lightweight_config.business_terms),
            "synonym_count": self._count_config_synonyms(lightweight_config),
            "time_rule_count": len(lightweight_config.time_rules),
            "sensitive_field_count": len(lightweight_config.sensitive_fields),
            "drilldown_rule_count": len(lightweight_config.drilldown_rules),
            "role_policy_count": len(lightweight_config.role_policies),
            "default_entity_table": lightweight_config.default_entity_table,
            "ready_for_first_query": bool(
                lightweight_config.metrics
                and lightweight_config.dimensions
                and lightweight_config.default_entity_table
            ),
        }
        return SemanticBootstrapRead(
            datasource_id=datasource_id,
            generated_at=datetime.now(UTC),
            industry_template=template_summary["key"],
            industry_template_label=template_summary["label"],
            suggested_config=config,
            lightweight_starter_config=lightweight_config,
            notes=notes,
            readiness_summary={
                "table_count": len(profile.table_profiles),
                "profile_metric_suggestion_count": len(base.metric_suggestions),
                "profile_dimension_suggestion_count": len(base.dimension_suggestions),
                "config_metric_count": len(config.metrics),
                "config_dimension_count": len(config.dimensions),
                "business_term_count": len(config.business_terms),
                "time_rule_count": len(config.time_rules),
                "default_entity_table": config.default_entity_table,
                "industry_template_applied": template_summary["applied"],
                "industry_template_label": template_summary["label"],
                "industry_metric_match_count": template_summary["metric_count"],
                "industry_dimension_match_count": template_summary["dimension_count"],
                "dictionary_entry_count": dictionary_summary["entry_count"],
                "dictionary_metric_count": dictionary_summary["metric_count"],
                "dictionary_dimension_count": dictionary_summary["dimension_count"],
                "dictionary_parser_mode": dictionary_summary["parser_mode"],
                "starter_question_count": len(starter_questions),
                "analysis_template_count": len(analysis_templates),
                "ready_for_first_query": bool(
                    config.metrics and config.dimensions and config.default_entity_table
                ),
                "lightweight_ready_for_first_query": lightweight_readiness_summary[
                    "ready_for_first_query"
                ],
                "lightweight_business_term_count": lightweight_readiness_summary[
                    "business_term_count"
                ],
                "lightweight_synonym_count": lightweight_readiness_summary["synonym_count"],
            },
            lightweight_readiness_summary=lightweight_readiness_summary,
            starter_questions=starter_questions,
            analysis_templates=analysis_templates,
            recommended_actions=recommended_actions,
        )

    def _apply_template(
        self,
        config: SemanticConfig,
        snapshot: dict[str, Any],
        profile: Any,
        template_key: str | None,
    ) -> dict[str, Any]:
        normalized = (template_key or "").strip().lower()
        if normalized not in self.INDUSTRY_TEMPLATES:
            return {
                "applied": False,
                "key": None,
                "label": None,
                "metric_count": 0,
                "dimension_count": 0,
            }
        template = self.INDUSTRY_TEMPLATES[normalized]
        columns = self._available_columns(snapshot)
        profile_map = {item.table_name: item for item in profile.table_profiles}
        metric_count = 0
        dimension_count = 0
        for item in template["metrics"]:
            match = self._find_match(columns, item["columns"])
            if match and self._upsert_metric(
                config,
                match["table"],
                match["column"],
                item["name"],
                item["expr"],
                item["synonyms"],
                profile_map.get(match["table"]),
            ):
                metric_count += 1
        for item in template["dimensions"]:
            match = self._find_match(columns, item["columns"])
            if match and self._upsert_dimension(
                config, match["table"], match["column"], item["name"], item["synonyms"]
            ):
                dimension_count += 1
        self._ensure_time_rules(config, template["time_rules"])
        self._ensure_drilldown_rules(config, template["drilldown_rules"])
        if not config.default_entity_table:
            config.default_entity_table = self.suggestion_service._suggest_default_entity_table(
                profile
            )
        return {
            "applied": True,
            "key": normalized,
            "label": template["label"],
            "metric_count": metric_count,
            "dimension_count": dimension_count,
        }

    def _build_starter_questions(
        self, config: SemanticConfig, template_key: str | None
    ) -> list[str]:
        if template_key and template_key in self.INDUSTRY_TEMPLATES:
            return list(self.INDUSTRY_TEMPLATES[template_key].get("starter_questions", []))
        first_metric = config.metrics[0].name if config.metrics else "核心指标"
        first_dimension = config.dimensions[0].name if config.dimensions else "关键维度"
        return [
            f"最近30天{first_metric}按{first_dimension}的表现如何？",
            f"上个月哪个{first_dimension}的{first_metric}变化最大？",
            f"如果继续下钻，{first_metric}异常主要集中在哪些{first_dimension}？",
        ]

    def _build_analysis_templates(
        self, config: SemanticConfig, template_key: str | None
    ) -> list[SemanticAnalysisTemplateRead]:
        if template_key and template_key in self.INDUSTRY_TEMPLATES:
            raw_templates = self.INDUSTRY_TEMPLATES[template_key].get("analysis_templates", [])
            return [
                SemanticAnalysisTemplateRead(**item)
                for item in raw_templates
                if isinstance(item, dict)
            ]
        first_metric = config.metrics[0].name if config.metrics else "核心指标"
        first_dimension = config.dimensions[0].name if config.dimensions else "关键维度"
        return [
            SemanticAnalysisTemplateRead(
                key="generic_metric_scan",
                title="核心指标扫描",
                question=f"最近30天{first_metric}按{first_dimension}的表现如何？",
                goal="帮助管理员在冷启动后先完成第一轮结构化业务验证。",
            ),
            SemanticAnalysisTemplateRead(
                key="generic_outlier_scan",
                title="异常波动排查",
                question=f"上个月哪个{first_dimension}的{first_metric}变化最大？",
                goal="优先识别最值得继续追问的异常点，再回主链做原因分析。",
            ),
        ]

    def _build_recommended_actions(
        self,
        config: SemanticConfig,
        *,
        ready_for_first_query: bool,
        lightweight_ready_for_first_query: bool,
        lightweight_business_term_count: int,
        lightweight_synonym_count: int,
        template_label: str | None,
        dictionary_entry_count: int,
    ) -> list[SemanticRecommendedActionRead]:
        actions = [
            SemanticRecommendedActionRead(
                key="review_bootstrap",
                label="复核首版语义层",
                description="优先检查指标表达式、时间字段和同义词是否符合真实业务口径，再决定是否直接保存。",
                target="semantic_config",
            )
        ]
        if ready_for_first_query:
            actions.append(
                SemanticRecommendedActionRead(
                    key="validate_in_workbench",
                    label="带模板问题回查询工作台验证",
                    description="冷启动草案已经达到首轮可问状态，建议立刻用模板问题验证问句、SQL 和图表输出是否一致。",
                    target="workbench",
                )
            )
        else:
            actions.append(
                SemanticRecommendedActionRead(
                    key="fill_semantic_gaps",
                    label="先补齐关键指标或维度",
                    description="当前草案还没达到首轮可问条件，优先补默认主体表、至少一个核心指标和一个核心维度。",
                    target="semantic_config",
                )
            )
        if template_label:
            actions.append(
                SemanticRecommendedActionRead(
                    key="align_template_terms",
                    label=f"核对 {template_label} 模板业务词",
                    description="检查模板里的行业词、指标名和 drilldown 规则是否真的适配当前企业，而不是直接照搬。",
                    target="semantic_config",
                )
            )
        if lightweight_ready_for_first_query:
            actions.append(
                SemanticRecommendedActionRead(
                    key="validate_lightweight_starter",
                    label="优先验证轻量启动配置",
                    description=(
                        "系统已生成一份去掉 synonym/business_terms 的 lightweight starter config，"
                        "建议先用它验证 LLM-first 主链在低词表依赖下是否已经可问。"
                    ),
                    target="semantic_config",
                )
            )
        elif lightweight_business_term_count > 0 or lightweight_synonym_count > 0:
            actions.append(
                SemanticRecommendedActionRead(
                    key="trim_lexical_hints",
                    label="继续压缩词表依赖",
                    description="当前轻量配置仍依赖部分词表提示，请继续检查是否能在不影响首轮可问性的情况下进一步裁剪。",
                    target="semantic_config",
                )
            )
        if dictionary_entry_count == 0:
            actions.append(
                SemanticRecommendedActionRead(
                    key="add_dictionary",
                    label="补充字段说明或数据字典",
                    description="如果首版草案仍然偏粗糙，下一步最有效的增强通常是补充字段注释或数据字典。",
                    target="semantic_config",
                )
            )
        elif config.default_entity_table:
            actions.append(
                SemanticRecommendedActionRead(
                    key="confirm_default_entity",
                    label="确认默认主体表",
                    description=f"当前默认主体表是 {config.default_entity_table}，请确认它是否真的适合承接首轮业务问句。",
                    target="semantic_config",
                )
            )
        return actions

    def _apply_dictionary_text(
        self,
        config: SemanticConfig,
        snapshot: dict[str, Any],
        profile: Any,
        dictionary_text: str | None,
    ) -> dict[str, Any]:
        summary: dict[str, Any] = {
            "entry_count": 0,
            "metric_count": 0,
            "dimension_count": 0,
            "parser_mode": "none",
        }
        if not dictionary_text or not dictionary_text.strip():
            return summary
        entries, parser_mode = self._parse_dictionary_entries(dictionary_text)
        summary["parser_mode"] = parser_mode
        if not entries:
            return summary
        columns = self._available_columns(snapshot)
        profile_map = {item.table_name: item for item in profile.table_profiles}
        for entry in entries:
            table_name = str(entry.get("table") or "").split(".")[-1]
            column_name = str(entry.get("column") or "").strip('`"')
            actual = columns.get(table_name, {}).get(column_name.lower())
            if not actual:
                continue
            role = self._infer_role(entry)
            label = str(entry.get("label") or entry.get("comment") or actual).strip()
            synonyms = self._normalize_synonyms(entry.get("synonyms", []))
            if role == "metric":
                expr = self._dictionary_expression(actual, label)
                if self._upsert_metric(
                    config, table_name, actual, label, expr, synonyms, profile_map.get(table_name)
                ):
                    summary["metric_count"] += 1
            else:
                if self._upsert_dimension(config, table_name, actual, label, synonyms):
                    summary["dimension_count"] += 1
            summary["entry_count"] += 1
        if not config.default_entity_table:
            config.default_entity_table = self.suggestion_service._suggest_default_entity_table(
                profile
            )
        return summary

    def _upsert_metric(
        self,
        config: SemanticConfig,
        table_name: str,
        column_name: str,
        label: str,
        expr_template: str,
        synonyms: list[str],
        table_profile: Any | None,
    ) -> bool:
        existing = next(
            (
                item
                for item in config.metrics
                if item.source_table == table_name and column_name in item.expression
            ),
            None,
        )
        created = existing is None
        expression = expr_template.format(column=column_name)
        if existing is None:
            config.metrics.append(
                SemanticMetricDefinition(
                    name=label,
                    expression=expression,
                    source_table=table_name,
                    display_name=label,
                    synonyms=synonyms,
                    default_time_column=table_profile.suggested_time_column
                    if table_profile
                    else None,
                    priority=160,
                )
            )
        else:
            if self._is_auto_name(existing.name, column_name):
                existing.name = label
            existing.display_name = label
            existing.synonyms = self._merge_strings(existing.synonyms, synonyms)
            existing.default_time_column = existing.default_time_column or (
                table_profile.suggested_time_column if table_profile else None
            )
        self._ensure_business_terms(config, label, "metric", synonyms)
        return created

    def _upsert_dimension(
        self,
        config: SemanticConfig,
        table_name: str,
        column_name: str,
        label: str,
        synonyms: list[str],
    ) -> bool:
        existing = next(
            (
                item
                for item in config.dimensions
                if item.source_table == table_name and item.column == column_name
            ),
            None,
        )
        created = existing is None
        if existing is None:
            config.dimensions.append(
                SemanticDimensionDefinition(
                    name=label,
                    source_table=table_name,
                    column=column_name,
                    display_name=label,
                    synonyms=synonyms,
                    drilldown_to=[],
                )
            )
        else:
            if self._is_auto_name(existing.name, column_name):
                existing.name = label
            existing.display_name = label
            existing.synonyms = self._merge_strings(existing.synonyms, synonyms)
        self._ensure_business_terms(config, label, "dimension", synonyms)
        return created

    def _available_columns(self, snapshot: dict[str, Any]) -> dict[str, dict[str, str]]:
        return {
            str(table.get("name")): {
                str(column.get("name")).lower(): str(column.get("name"))
                for column in table.get("columns", [])
                if column.get("name")
            }
            for table in snapshot.get("tables", [])
            if table.get("name")
        }

    def _find_match(
        self, available_columns: dict[str, dict[str, str]], candidates: list[str]
    ) -> dict[str, str] | None:
        lowered = [item.lower() for item in candidates]
        for table_name, columns in available_columns.items():
            for candidate in lowered:
                actual = columns.get(candidate)
                if actual:
                    return {"table": table_name, "column": actual}
        return None

    def _parse_dictionary_entries(self, raw_text: str) -> tuple[list[dict[str, Any]], str]:
        stripped = raw_text.strip()
        try:
            payload = json.loads(stripped)
        except json.JSONDecodeError:
            payload = None
        if isinstance(payload, dict):
            payload = (
                payload.get("entries")
                if isinstance(payload.get("entries"), list)
                else payload.get("columns")
            )
        if isinstance(payload, list):
            return [
                self._normalize_entry(item) for item in payload if isinstance(item, dict)
            ], "json"
        lines = [line for line in stripped.splitlines() if line.strip()]
        if len(lines) >= 2 and any(symbol in lines[0] for symbol in ("\t", "|", ",")):
            delimiter = "\t" if "\t" in lines[0] else "|" if "|" in lines[0] else ","
            reader = csv.DictReader(io.StringIO(stripped), delimiter=delimiter)
            return [self._normalize_entry(dict(row)) for row in reader if row], "table"
        entries: list[dict[str, Any]] = []
        current_table: str | None = None
        for line in lines:
            create_match = self.CREATE_TABLE_PATTERN.search(line)
            if create_match:
                current_table = create_match.group("table").split(".")[-1].strip('`"')
                continue
            comment_on_match = self.COMMENT_ON_COLUMN_PATTERN.search(line)
            if comment_on_match:
                entries.append(
                    self._normalize_entry(
                        {
                            "table": comment_on_match.group("table").split(".")[-1],
                            "column": comment_on_match.group("column"),
                            "label": comment_on_match.group("comment"),
                            "comment": comment_on_match.group("comment"),
                        }
                    )
                )
                continue
            if current_table is None:
                continue
            column_match = self.COLUMN_COMMENT_PATTERN.search(line.strip())
            if column_match and column_match.group("comment"):
                entries.append(
                    self._normalize_entry(
                        {
                            "table": current_table,
                            "column": column_match.group("column"),
                            "label": column_match.group("comment"),
                            "comment": column_match.group("comment"),
                        }
                    )
                )
        return entries, "ddl" if entries else "unknown"

    def _normalize_entry(self, entry: dict[str, Any]) -> dict[str, Any]:
        key_map = {
            "table": "table",
            "source_table": "table",
            "tablename": "table",
            "column": "column",
            "field": "column",
            "column_name": "column",
            "label": "label",
            "display_name": "label",
            "name": "label",
            "comment": "comment",
            "description": "description",
            "role": "role",
            "type": "role",
            "synonyms": "synonyms",
            "aliases": "synonyms",
        }
        normalized: dict[str, Any] = {}
        for raw_key, value in entry.items():
            mapped_key = key_map.get(str(raw_key).strip().lower())
            if mapped_key is None:
                continue
            normalized[mapped_key] = value
        normalized["table"] = str(normalized.get("table") or "").strip().split(".")[-1]
        normalized["column"] = str(normalized.get("column") or "").strip().strip('`"')
        normalized["label"] = str(normalized.get("label") or "").strip()
        normalized["comment"] = str(normalized.get("comment") or "").strip()
        normalized["description"] = str(normalized.get("description") or "").strip()
        normalized["role"] = str(normalized.get("role") or "").strip().lower()
        normalized["synonyms"] = self._normalize_synonyms(normalized.get("synonyms", []))
        return normalized

    def _infer_role(self, entry: dict[str, Any]) -> str:
        explicit = str(entry.get("role") or "").lower()
        if explicit in {"metric", "measure", "指标"}:
            return "metric"
        if explicit in {"time", "date", "时间"}:
            return "time"
        evidence = " ".join(
            [
                str(entry.get("column") or ""),
                str(entry.get("label") or ""),
                str(entry.get("comment") or ""),
                str(entry.get("description") or ""),
            ]
        ).lower()
        if any(item in evidence for item in ("date", "time", "_at", "日期", "时间", "月份")):
            return "time"
        if any(
            item in evidence
            for item in (
                "amount",
                "revenue",
                "profit",
                "count",
                "qty",
                "gmv",
                "mrr",
                "arr",
                "营收",
                "利润",
                "数量",
                "单量",
                "率",
            )
        ):
            return "metric"
        return "dimension"

    def _dictionary_expression(self, column_name: str, label: str) -> str:
        evidence = f"{column_name} {label}".lower()
        if any(item in evidence for item in ("rate", "ratio", "avg", "mean", "率", "平均")):
            return f"AVG({column_name})"
        if any(item in evidence for item in ("count", "订单数", "用户数", "客户数")):
            return f"COUNT(DISTINCT {column_name})"
        return f"SUM({column_name})"

    def _normalize_synonyms(self, raw_value: Any) -> list[str]:
        if isinstance(raw_value, list):
            values = raw_value
        elif isinstance(raw_value, str):
            values = re.split(r"[,;/|、]+", raw_value)
        else:
            values = []
        return [str(item).strip() for item in values if str(item).strip()]

    def _ensure_business_terms(
        self, config: SemanticConfig, name: str, target_type: str, synonyms: list[str]
    ) -> None:
        existing = {
            (item.term, item.target_type, item.target_name) for item in config.business_terms
        }
        for synonym in synonyms:
            signature = (synonym, target_type, name)
            if signature in existing:
                continue
            config.business_terms.append(
                BusinessTermDefinition(term=synonym, target_type=target_type, target_name=name)
            )
            existing.add(signature)

    def _ensure_time_rules(
        self, config: SemanticConfig, rules: list[tuple[str, str, int | None]]
    ) -> None:
        existing = {(item.phrase, item.mode, item.value) for item in config.time_rules}
        for phrase, mode, value in rules:
            signature = (phrase, mode, value)
            if signature in existing:
                continue
            config.time_rules.append(TimeRuleDefinition(phrase=phrase, mode=mode, value=value))
            existing.add(signature)

    def _ensure_drilldown_rules(self, config: SemanticConfig, rules: list[dict[str, Any]]) -> None:
        existing = {(item.metric_name, tuple(item.dimensions)) for item in config.drilldown_rules}
        available_metrics = {item.name for item in config.metrics}
        available_dimensions = {item.name for item in config.dimensions}
        for rule in rules:
            metric_name = str(rule.get("metric_name") or "")
            dimensions = [
                item for item in rule.get("dimensions", []) if item in available_dimensions
            ]
            signature = (metric_name, tuple(dimensions))
            if metric_name not in available_metrics or not dimensions or signature in existing:
                continue
            config.drilldown_rules.append(
                DrilldownRuleDefinition(
                    metric_name=metric_name,
                    dimensions=dimensions,
                    description=rule.get("description"),
                )
            )
            existing.add(signature)

    def _merge_strings(self, current: list[str], incoming: list[str]) -> list[str]:
        seen = set(current)
        merged = list(current)
        for item in incoming:
            if item in seen:
                continue
            merged.append(item)
            seen.add(item)
        return merged

    def _is_auto_name(self, current_name: str, column_name: str) -> bool:
        default_label, _ = self.suggestion_service._suggest_label(column_name)
        return current_name in {column_name, default_label}

    def _build_lightweight_starter_config(self, config: SemanticConfig) -> SemanticConfig:
        lightweight = config.model_copy(deep=True)
        for metric in lightweight.metrics:
            metric.synonyms = []
        for dimension in lightweight.dimensions:
            dimension.synonyms = []
        lightweight.business_terms = []
        return lightweight

    def _count_config_synonyms(self, config: SemanticConfig) -> int:
        return sum(len(metric.synonyms) for metric in config.metrics) + sum(
            len(dimension.synonyms) for dimension in config.dimensions
        )
