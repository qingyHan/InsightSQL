from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ContractGateEvaluation:
    plan_node_matched: bool
    plan_node_detail: dict[str, Any]
    join_path_matched: bool
    join_path_detail: dict[str, Any]
    dependency_contract_matched: bool
    dependency_contract_detail: dict[str, Any]
    cross_step_input_matched: bool
    cross_step_input_detail: dict[str, Any]
    source_step_graph_matched: bool
    source_step_graph_detail: dict[str, Any]
    wrapper_chain_matched: bool
    wrapper_chain_detail: dict[str, Any]
    post_node_chain_matched: bool
    post_node_chain_detail: dict[str, Any]
    step_graph_matched: bool
    step_graph_detail: dict[str, Any]
    plan_segment_matched: bool
    plan_segment_detail: dict[str, Any]

    @property
    def required_gate_checks(self) -> tuple[tuple[str, dict[str, Any], bool], ...]:
        return (
            (
                "dependency_contract",
                self.dependency_contract_detail,
                self.dependency_contract_matched,
            ),
            ("cross_step_input", self.cross_step_input_detail, self.cross_step_input_matched),
            (
                "source_step_graph",
                self.source_step_graph_detail,
                self.source_step_graph_matched,
            ),
            ("wrapper_chain", self.wrapper_chain_detail, self.wrapper_chain_matched),
            ("post_node_chain", self.post_node_chain_detail, self.post_node_chain_matched),
            ("step_graph", self.step_graph_detail, self.step_graph_matched),
            ("plan_segment", self.plan_segment_detail, self.plan_segment_matched),
        )

    @property
    def blockers(self) -> list[str]:
        return [
            name
            for name, detail, matched in self.required_gate_checks
            if detail.get("required", False) and not matched
        ]

    @property
    def required_count(self) -> int:
        return sum(1 for _name, detail, _matched in self.required_gate_checks if detail.get("required", False))

    @property
    def matched(self) -> bool:
        return not self.blockers


class ContractGateEvaluator:
    """Evaluates structural SQL/plan contracts for deep query cases."""

    _POST_NODE_INFERABLE_TYPES = {"sort", "limit", "having", "window"}

    def evaluate_case_contracts(
        self,
        *,
        item: dict[str, Any],
        observed_plan_node_types: list[str],
        grounded_context: dict[str, Any],
        sql_draft_payload: Any,
    ) -> ContractGateEvaluation:
        expected_plan_nodes = self.expected_plan_node_types(item)
        expected_join_path_tables = self.expected_join_path_tables(item)
        expected_dependency_contract_signatures = self.expected_dependency_contract_signatures(
            item
        )
        expected_cross_step_input_signatures = self.expected_cross_step_input_signatures(item)
        expected_source_step_graph_signatures = self.expected_source_step_graph_signatures(item)
        expected_wrapper_chain_signatures = self.expected_wrapper_chain_signatures(item)
        expected_post_node_chain_signatures = self.expected_post_node_chain_signatures(item)
        expected_step_graph_signatures = self.expected_step_graph_signatures(item)
        expected_plan_segment_signatures = self.expected_plan_segment_signatures(item)

        plan_node_matched, plan_node_detail = self.evaluate_plan_node_match(
            expected_plan_nodes,
            observed_plan_node_types,
        )
        join_path_matched, join_path_detail = self.evaluate_join_path_match(
            expected_join_path_tables,
            grounded_context,
        )
        dependency_contract_matched, dependency_contract_detail = (
            self.evaluate_dependency_contract_match(
                expected_dependency_contract_signatures,
                sql_draft_payload,
            )
        )
        cross_step_input_matched, cross_step_input_detail = self.evaluate_cross_step_input_match(
            expected_cross_step_input_signatures,
            sql_draft_payload,
        )
        source_step_graph_matched, source_step_graph_detail = (
            self.evaluate_source_step_graph_match(
                expected_source_step_graph_signatures,
                sql_draft_payload,
            )
        )
        wrapper_chain_matched, wrapper_chain_detail = self.evaluate_wrapper_chain_match(
            expected_wrapper_chain_signatures,
            sql_draft_payload,
        )
        post_node_chain_matched, post_node_chain_detail = self.evaluate_post_node_chain_match(
            expected_post_node_chain_signatures,
            sql_draft_payload,
        )
        step_graph_matched, step_graph_detail = self.evaluate_step_graph_match(
            expected_step_graph_signatures,
            sql_draft_payload,
        )
        plan_segment_matched, plan_segment_detail = self.evaluate_plan_segment_match(
            expected_plan_segment_signatures,
            sql_draft_payload,
        )

        return ContractGateEvaluation(
            plan_node_matched=plan_node_matched,
            plan_node_detail=plan_node_detail,
            join_path_matched=join_path_matched,
            join_path_detail=join_path_detail,
            dependency_contract_matched=dependency_contract_matched,
            dependency_contract_detail=dependency_contract_detail,
            cross_step_input_matched=cross_step_input_matched,
            cross_step_input_detail=cross_step_input_detail,
            source_step_graph_matched=source_step_graph_matched,
            source_step_graph_detail=source_step_graph_detail,
            wrapper_chain_matched=wrapper_chain_matched,
            wrapper_chain_detail=wrapper_chain_detail,
            post_node_chain_matched=post_node_chain_matched,
            post_node_chain_detail=post_node_chain_detail,
            step_graph_matched=step_graph_matched,
            step_graph_detail=step_graph_detail,
            plan_segment_matched=plan_segment_matched,
            plan_segment_detail=plan_segment_detail,
        )

    def expected_plan_node_types(self, item: dict[str, Any]) -> list[str]:
        for payload in _candidate_payloads(item):
            plan_nodes = payload.get("expected_plan_nodes") or payload.get("plan_nodes")
            normalized = normalize_text_list(plan_nodes)
            if normalized:
                return normalized
        return self.infer_expected_plan_nodes_from_reference_sql(item)

    def expected_join_path_tables(self, item: dict[str, Any]) -> list[str]:
        for payload in _candidate_payloads(item):
            join_path_tables = payload.get("expected_join_path_tables") or payload.get(
                "join_path_tables"
            )
            normalized = normalize_text_list(join_path_tables)
            if normalized:
                return normalized
        return self.infer_expected_join_path_tables_from_reference_sql(item)

    def expected_dependency_contract_signatures(self, item: dict[str, Any]) -> list[str]:
        return _expected_text_list(
            item,
            "expected_dependency_contract_signatures",
            "dependency_contract_signatures",
        )

    def expected_cross_step_input_signatures(self, item: dict[str, Any]) -> list[str]:
        return _expected_text_list(
            item,
            "expected_cross_step_input_signatures",
            "cross_step_input_signatures",
        )

    def expected_source_step_graph_signatures(self, item: dict[str, Any]) -> list[str]:
        return _expected_text_list(
            item,
            "expected_source_step_graph_signatures",
            "source_step_graph_signatures",
        )

    def expected_wrapper_chain_signatures(self, item: dict[str, Any]) -> list[str]:
        explicit = _expected_text_list(
            item,
            "expected_wrapper_chain_signatures",
            "wrapper_chain_signatures",
        )
        return explicit or self.infer_expected_wrapper_chain_signatures_from_reference_sql(item)

    def expected_post_node_chain_signatures(self, item: dict[str, Any]) -> list[str]:
        explicit = _expected_text_list(
            item,
            "expected_post_node_chain_signatures",
            "post_node_chain_signatures",
        )
        return explicit or self.infer_expected_post_node_chain_signatures_from_reference_sql(item)

    def expected_step_graph_signatures(self, item: dict[str, Any]) -> list[str]:
        return _expected_text_list(
            item,
            "expected_step_graph_signatures",
            "step_graph_signatures",
        )

    def expected_plan_segment_signatures(self, item: dict[str, Any]) -> list[str]:
        return _expected_text_list(
            item,
            "expected_plan_segment_signatures",
            "plan_segment_signatures",
        )

    def infer_expected_plan_nodes_from_reference_sql(self, item: dict[str, Any]) -> list[str]:
        reference_sql = reference_sql_text(item)
        if not reference_sql:
            return []
        inferred = [
            node_type
            for node_type, pattern in _PLAN_NODE_INFERENCE_RULES
            if re.search(pattern, reference_sql)
        ]
        if reference_sql_has_semantic_limit(reference_sql):
            inferred.append("limit")
        if reference_sql_has_subquery_wrapper(reference_sql):
            inferred.append("subquery")
        return list(dict.fromkeys(inferred))

    def infer_expected_join_path_tables_from_reference_sql(
        self, item: dict[str, Any]
    ) -> list[str]:
        reference_sql = reference_sql_text(item)
        if not reference_sql or not re.search(r"(?i)\bJOIN\b", reference_sql):
            return []
        cte_names = {
            match.group(1).casefold()
            for match in re.finditer(
                r"(?i)(?:WITH|,)\s+([A-Za-z_][A-Za-z0-9_]*)\s+AS\s*\(", reference_sql
            )
        }
        table_names = [
            match.group(1)
            for match in re.finditer(
                r"(?i)\b(?:FROM|JOIN)\s+([A-Za-z_][A-Za-z0-9_]*)", reference_sql
            )
            if match.group(1).casefold() not in cte_names
        ]
        return list(dict.fromkeys(table_names))

    def infer_expected_wrapper_chain_signatures_from_reference_sql(
        self, item: dict[str, Any]
    ) -> list[str]:
        reference_sql = reference_sql_text(item)
        if not reference_sql:
            return []
        wrapper_nodes: list[str] = []
        if re.search(r"(?i)\bWITH\b", reference_sql):
            wrapper_nodes.append("cte")
        if reference_sql_has_subquery_wrapper(reference_sql):
            wrapper_nodes.append("subquery")
        return [" -> ".join(wrapper_nodes)] if wrapper_nodes else []

    def infer_expected_post_node_chain_signatures_from_reference_sql(
        self, item: dict[str, Any]
    ) -> list[str]:
        reference_sql = reference_sql_text(item)
        if not reference_sql:
            return []
        post_nodes: list[str] = []
        if re.search(r"(?i)\bHAVING\b", reference_sql):
            post_nodes.append("having")
        if re.search(r"(?i)\b(?:ROW_NUMBER|RANK|DENSE_RANK)\s*\(\s*\)\s*OVER\b", reference_sql):
            post_nodes.append("window")
        if re.search(r"(?i)\bORDER\s+BY\b", reference_sql):
            post_nodes.append("sort")
        if reference_sql_has_semantic_limit(reference_sql):
            post_nodes.append("limit")
        return [" -> ".join(post_nodes)] if post_nodes else []

    def observed_plan_node_types(
        self,
        logical_node_types: list[str],
        sql_draft_payload: Any,
    ) -> list[str]:
        observed = normalize_text_list(logical_node_types)
        steps = sql_draft_payload.get("steps", []) if isinstance(sql_draft_payload, dict) else []
        for step in steps:
            if not isinstance(step, dict):
                continue
            derived_spec = step.get("derived_spec", {})
            if isinstance(derived_spec, dict):
                terminal_node_type = str(
                    derived_spec.get("compiled_terminal_node_type") or ""
                ).strip()
                if terminal_node_type:
                    observed.append(terminal_node_type)
                for key in ("compiled_wrapper_chain", "compiled_post_node_chain"):
                    payload = derived_spec.get(key)
                    if not isinstance(payload, list):
                        continue
                    for item in payload:
                        if not isinstance(item, dict):
                            continue
                        node_type = str(item.get("node_type") or "").strip()
                        if node_type:
                            observed.append(node_type)
            sql = str(step.get("sql") or "")
            if sql:
                observed.extend(infer_plan_nodes_from_sql_text(sql))
        return list(dict.fromkeys(normalize_text_list(observed)))

    def evaluate_plan_node_match(
        self,
        expected_plan_nodes: list[str],
        observed_plan_nodes: list[str],
    ) -> tuple[bool, dict[str, Any]]:
        expected_set = set(normalize_text_list(expected_plan_nodes))
        if not expected_set:
            return False, {"evaluated": False, "reason": "no_expected_plan_nodes"}
        observed_set = set(normalize_text_list(observed_plan_nodes))
        missing = sorted(
            node for node in expected_set if not plan_node_satisfied(node, observed_set)
        )
        matched = not missing
        return matched, {
            "evaluated": True,
            "expected_plan_nodes": sorted(expected_set),
            "observed_plan_nodes": sorted(observed_set),
            "missing_plan_nodes": missing,
            "extra_plan_nodes": sorted(observed_set - expected_set),
            "comparison_mode": "expected_subset_of_observed_with_semantic_equivalence",
            "reason": "matched" if matched else "missing_expected_plan_nodes",
        }

    def evaluate_join_path_match(
        self,
        expected_join_path_tables: list[str],
        grounded_context: dict[str, Any],
    ) -> tuple[bool, dict[str, Any]]:
        expected_set = set(normalize_text_list(expected_join_path_tables))
        if not expected_set:
            return False, {"evaluated": False, "reason": "no_expected_join_path_tables"}
        join_path_candidates = (
            grounded_context.get("join_path_candidates", [])
            if isinstance(grounded_context, dict)
            and isinstance(grounded_context.get("join_path_candidates"), list)
            else []
        )
        observed_paths: list[list[str]] = []
        observed_sets: list[set[str]] = []
        for item in join_path_candidates:
            if not isinstance(item, dict):
                continue
            path = normalize_text_list(item.get("path"))
            if not path:
                continue
            observed_paths.append(path)
            observed_sets.append(set(path))
        if not observed_sets and isinstance(grounded_context, dict):
            required_tables = normalize_text_list(grounded_context.get("required_tables"))
            if required_tables:
                observed_paths.append(required_tables)
                observed_sets.append(set(required_tables))
        matched = any(expected_set.issubset(path_tables) for path_tables in observed_sets)
        return matched, {
            "evaluated": True,
            "expected_join_path_tables": sorted(expected_set),
            "observed_join_paths": observed_paths,
            "comparison_mode": "expected_subset_of_observed_path",
            "reason": "matched" if matched else "expected_join_path_not_found",
        }

    def evaluate_dependency_contract_match(
        self,
        expected_dependency_contract_signatures: list[str],
        sql_draft_payload: Any,
    ) -> tuple[bool, dict[str, Any]]:
        expected_set = set(normalize_text_list(expected_dependency_contract_signatures))
        if not expected_set:
            return _not_required("no_expected_dependency_contract_signatures")
        observed_signatures: list[str] = []
        for derived_spec, _step in iter_derived_specs(sql_draft_payload):
            compiled_signature = str(
                derived_spec.get("compiled_dependency_signature") or ""
            ).strip()
            if compiled_signature and compiled_signature not in observed_signatures:
                observed_signatures.append(compiled_signature)
                continue
            compiled_contract = derived_spec.get("compiled_dependency_contract")
            if not isinstance(compiled_contract, list):
                continue
            fragments: list[str] = []
            for item in compiled_contract:
                if not isinstance(item, dict):
                    continue
                source_step_id = str(item.get("source_step_id") or "").strip()
                role = str(item.get("role") or "").strip()
                binding_dimension = str(item.get("binding_dimension") or "").strip()
                if not source_step_id or not role:
                    continue
                fragment = f"{source_step_id}[{role}]"
                if binding_dimension:
                    fragment = f"{fragment}:{binding_dimension}"
                fragments.append(fragment)
            if fragments:
                signature = " -> ".join(fragments)
                if signature not in observed_signatures:
                    observed_signatures.append(signature)
        return _signature_match_detail(
            "dependency_contract",
            expected_set,
            set(observed_signatures),
        )

    def evaluate_cross_step_input_match(
        self,
        expected_cross_step_input_signatures: list[str],
        sql_draft_payload: Any,
    ) -> tuple[bool, dict[str, Any]]:
        expected_set = set(normalize_text_list(expected_cross_step_input_signatures))
        if not expected_set:
            return _not_required("no_expected_cross_step_input_signatures")
        observed_signatures: list[str] = []
        for derived_spec, _step in iter_derived_specs(sql_draft_payload):
            compiled_cross_step_inputs = derived_spec.get("compiled_cross_step_input_nodes")
            if not isinstance(compiled_cross_step_inputs, list):
                continue
            fragments: list[str] = []
            for item in compiled_cross_step_inputs:
                if not isinstance(item, dict):
                    continue
                node_id = str(item.get("node_id") or "").strip()
                node_type = str(item.get("node_type") or "").strip()
                source_step_id = str(item.get("source_step_id") or "").strip()
                if not node_id or not node_type or not source_step_id:
                    continue
                fragments.append(f"{node_id}[{node_type}@{source_step_id}]")
            if fragments:
                signature = " -> ".join(fragments)
                if signature not in observed_signatures:
                    observed_signatures.append(signature)
        return _signature_match_detail("cross_step_input", expected_set, set(observed_signatures))

    def evaluate_source_step_graph_match(
        self,
        expected_source_step_graph_signatures: list[str],
        sql_draft_payload: Any,
    ) -> tuple[bool, dict[str, Any]]:
        expected_set = set(normalize_text_list(expected_source_step_graph_signatures))
        if not expected_set:
            return _not_required("no_expected_source_step_graph_signatures")
        observed_signatures: list[str] = []
        for derived_spec, _step in iter_derived_specs(sql_draft_payload):
            compiled_signature = str(
                derived_spec.get("compiled_source_step_graph_signature") or ""
            ).strip()
            if compiled_signature and compiled_signature not in observed_signatures:
                observed_signatures.append(compiled_signature)
                continue
            compiled_contracts = derived_spec.get("compiled_source_step_graph_contracts")
            if not isinstance(compiled_contracts, list):
                continue
            fragments: list[str] = []
            for item in compiled_contracts:
                if not isinstance(item, dict):
                    continue
                source_step_id = str(item.get("source_step_id") or "").strip()
                role = str(item.get("role") or "").strip()
                binding_dimension = str(item.get("binding_dimension") or "").strip()
                step_graph_signature = str(item.get("step_graph_signature") or "").strip()
                if not source_step_id or not role or not step_graph_signature:
                    continue
                role_fragment = f"{role}:{binding_dimension}" if binding_dimension else role
                fragments.append(f"{source_step_id}[{role_fragment}]=>{step_graph_signature}")
            if fragments:
                signature = " -> ".join(fragments)
                if signature not in observed_signatures:
                    observed_signatures.append(signature)
        return _signature_match_detail(
            "source_step_graph",
            expected_set,
            set(observed_signatures),
        )

    def evaluate_wrapper_chain_match(
        self,
        expected_wrapper_chain_signatures: list[str],
        sql_draft_payload: Any,
    ) -> tuple[bool, dict[str, Any]]:
        return self._evaluate_chain_match(
            "wrapper_chain",
            expected_wrapper_chain_signatures,
            self.compiled_chain_signatures_from_sql_draft(
                sql_draft_payload,
                "compiled_wrapper_chain",
            ),
            wrapper_materialization=True,
            comparison_mode="expected_subset_of_observed_with_materialized_wrapper_equivalence",
        )

    def evaluate_post_node_chain_match(
        self,
        expected_post_node_chain_signatures: list[str],
        sql_draft_payload: Any,
    ) -> tuple[bool, dict[str, Any]]:
        return self._evaluate_chain_match(
            "post_node_chain",
            expected_post_node_chain_signatures,
            self.compiled_chain_signatures_from_sql_draft(
                sql_draft_payload,
                "compiled_post_node_chain",
            ),
            ignore_trailing_limit=True,
            comparison_mode="expected_subset_of_observed_with_chain_normalization",
        )

    def evaluate_step_graph_match(
        self,
        expected_step_graph_signatures: list[str],
        sql_draft_payload: Any,
    ) -> tuple[bool, dict[str, Any]]:
        expected_set = set(normalize_text_list(expected_step_graph_signatures))
        if not expected_set:
            return _not_required("no_expected_step_graph_signatures")
        return _signature_match_detail(
            "step_graph",
            expected_set,
            self.compiled_step_graph_signatures_from_sql_draft(sql_draft_payload),
        )

    def evaluate_plan_segment_match(
        self,
        expected_plan_segment_signatures: list[str],
        sql_draft_payload: Any,
    ) -> tuple[bool, dict[str, Any]]:
        expected_set = set(normalize_text_list(expected_plan_segment_signatures))
        if not expected_set:
            return _not_required("no_expected_plan_segment_signatures")
        return _signature_match_detail(
            "plan_segment",
            expected_set,
            self.compiled_plan_segment_signatures_from_sql_draft(sql_draft_payload),
        )

    def compiled_chain_signatures_from_sql_draft(
        self, sql_draft_payload: Any, key: str
    ) -> set[str]:
        observed_signatures: set[str] = set()
        for derived_spec, step in iter_derived_specs(sql_draft_payload):
            signature = compiled_chain_signature(derived_spec.get(key))
            if signature:
                observed_signatures.add(signature)
            elif key == "compiled_post_node_chain":
                sql = str(step.get("sql") or "")
                if sql:
                    inferred = infer_plan_nodes_from_sql_text(sql)
                    post_nodes = [n for n in inferred if n in self._POST_NODE_INFERABLE_TYPES]
                    if post_nodes:
                        observed_signatures.add(" -> ".join(post_nodes))
        return observed_signatures

    def chain_signature_variants(
        self,
        signature: str,
        *,
        wrapper_materialization: bool = False,
        ignore_trailing_limit: bool = False,
    ) -> set[str]:
        nodes = split_chain_signature(signature)
        if not nodes:
            return set()
        variants = {join_chain_nodes(nodes)}
        compacted = compact_chain_nodes(nodes)
        variants.add(join_chain_nodes(compacted))
        if ignore_trailing_limit:
            for candidate in (nodes, compacted):
                if candidate and candidate[-1] == "limit":
                    variants.add(join_chain_nodes(candidate[:-1]))
            for candidate in (nodes, compacted):
                for index in range(1, len(candidate)):
                    variants.add(join_chain_nodes(candidate[index:]))
        if wrapper_materialization and all(node in {"cte", "subquery"} for node in nodes):
            materialized_nodes = ["materialized_wrapper" for _node in nodes]
            variants.add(join_chain_nodes(materialized_nodes))
            variants.add(join_chain_nodes(compact_chain_nodes(materialized_nodes)))
        return {variant for variant in variants if variant}

    def chain_signature_equivalent_set(
        self,
        signatures: set[str],
        *,
        wrapper_materialization: bool = False,
        ignore_trailing_limit: bool = False,
    ) -> set[str]:
        equivalent: set[str] = set()
        for signature in signatures:
            equivalent.update(
                self.chain_signature_variants(
                    signature,
                    wrapper_materialization=wrapper_materialization,
                    ignore_trailing_limit=ignore_trailing_limit,
                )
            )
        return equivalent

    def compiled_step_graph_signatures_from_sql_draft(self, sql_draft_payload: Any) -> set[str]:
        observed_signatures: set[str] = set()
        for derived_spec, _step in iter_derived_specs(sql_draft_payload):
            signature = str(derived_spec.get("compiled_step_graph_signature") or "").strip()
            if signature:
                observed_signatures.add(signature)
        return observed_signatures

    def compiled_plan_segment_signatures_from_sql_draft(self, sql_draft_payload: Any) -> set[str]:
        observed_signatures: set[str] = set()
        for derived_spec, _step in iter_derived_specs(sql_draft_payload):
            signature = compiled_plan_segment_signature(derived_spec.get("compiled_plan_segment"))
            if signature:
                observed_signatures.add(signature)
        return observed_signatures

    def compiled_chain_lengths_from_sql_draft(self, sql_draft_payload: Any, key: str) -> list[int]:
        lengths: list[int] = []
        for derived_spec, _step in iter_derived_specs(sql_draft_payload):
            payload = derived_spec.get(key)
            if not isinstance(payload, list):
                continue
            length = sum(
                1
                for item in payload
                if isinstance(item, dict) and str(item.get("node_type") or "").strip()
            )
            if length > 0:
                lengths.append(length)
        return lengths

    def max_compiled_chain_length(self, sql_draft_payload: Any, key: str) -> int:
        return max(self.compiled_chain_lengths_from_sql_draft(sql_draft_payload, key), default=0)

    def _evaluate_chain_match(
        self,
        name: str,
        expected_signatures: list[str],
        observed_set: set[str],
        *,
        wrapper_materialization: bool = False,
        ignore_trailing_limit: bool = False,
        comparison_mode: str,
    ) -> tuple[bool, dict[str, Any]]:
        expected_set = set(normalize_text_list(expected_signatures))
        if not expected_set:
            return _not_required(f"no_expected_{name}_signatures")
        observed_equivalent_set = self.chain_signature_equivalent_set(
            observed_set,
            wrapper_materialization=wrapper_materialization,
            ignore_trailing_limit=ignore_trailing_limit,
        )
        missing = sorted(
            signature
            for signature in expected_set
            if not (
                self.chain_signature_variants(
                    signature,
                    wrapper_materialization=wrapper_materialization,
                    ignore_trailing_limit=ignore_trailing_limit,
                )
                & observed_equivalent_set
            )
        )
        matched = not missing
        return matched, {
            "required": True,
            "evaluated": True,
            f"expected_{name}_signatures": sorted(expected_set),
            f"observed_{name}_signatures": sorted(observed_set),
            f"observed_{name}_equivalent_signatures": sorted(observed_equivalent_set),
            f"missing_{name}_signatures": missing,
            f"extra_{name}_signatures": sorted(observed_set - expected_set),
            "comparison_mode": comparison_mode,
            "reason": "matched" if matched else f"missing_expected_{name}_signatures",
        }


_PLAN_NODE_INFERENCE_RULES = [
    ("cte", r"(?i)\bWITH\b"),
    ("join", r"(?i)\bJOIN\b"),
    ("aggregate", r"(?i)\b(?:SUM|COUNT|AVG|MIN|MAX)\s*\("),
    ("having", r"(?i)\bHAVING\b"),
    ("window", r"(?i)\b(?:ROW_NUMBER|RANK|DENSE_RANK)\s*\(\s*\)\s*OVER\b"),
    ("sort", r"(?i)\bORDER\s+BY\b"),
]


def normalize_text_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    normalized: list[str] = []
    for item in value:
        text = str(item or "").strip()
        if text and text not in normalized:
            normalized.append(text)
    return normalized


def reference_sql_text(item: dict[str, Any]) -> str:
    reference_sql = item.get("reference_sql")
    return reference_sql if isinstance(reference_sql, str) else ""


def reference_sql_has_subquery_wrapper(reference_sql: str) -> bool:
    return bool(re.search(r"(?i)\b(?:FROM|JOIN)\s*\(", reference_sql))


def reference_sql_has_semantic_limit(reference_sql: str) -> bool:
    for match in re.finditer(r"(?i)\bLIMIT\s+(\d+)", reference_sql):
        if int(match.group(1)) != 200:
            return True
    return False


def infer_plan_nodes_from_sql_text(sql: str) -> list[str]:
    inferred = [node_type for node_type, pattern in _PLAN_NODE_INFERENCE_RULES if re.search(pattern, sql)]
    if reference_sql_has_subquery_wrapper(sql):
        inferred.append("subquery")
    if reference_sql_has_semantic_limit(sql):
        inferred.append("limit")
    return list(dict.fromkeys(inferred))


def plan_node_satisfied(expected_node: str, observed_set: set[str]) -> bool:
    if expected_node in observed_set:
        return True
    if expected_node in {"cte", "subquery"} and {"cte", "subquery"} & observed_set:
        return True
    if expected_node == "aggregate" and "group_by" in observed_set:
        return True
    return False


def iter_derived_specs(sql_draft_payload: Any) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    steps = sql_draft_payload.get("steps", []) if isinstance(sql_draft_payload, dict) else []
    pairs: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for step in steps:
        if not isinstance(step, dict):
            continue
        derived_spec = step.get("derived_spec", {})
        if isinstance(derived_spec, dict):
            pairs.append((derived_spec, step))
    return pairs


def compiled_chain_signature(payload: Any) -> str | None:
    if not isinstance(payload, list):
        return None
    node_types: list[str] = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        node_type = str(item.get("node_type") or "").strip()
        if node_type:
            node_types.append(node_type)
    if not node_types:
        return None
    return " -> ".join(node_types)


def split_chain_signature(signature: str) -> list[str]:
    return [part.strip() for part in str(signature or "").split("->") if part.strip()]


def compact_chain_nodes(nodes: list[str]) -> list[str]:
    compacted: list[str] = []
    for node in nodes:
        if compacted and compacted[-1] == node:
            continue
        compacted.append(node)
    return compacted


def join_chain_nodes(nodes: list[str]) -> str:
    return " -> ".join(nodes)


def compiled_plan_segment_signature(payload: Any) -> str | None:
    if not isinstance(payload, dict):
        return None
    signature = str(payload.get("segment_signature") or "").strip()
    if signature:
        return signature
    step_id = str(payload.get("step_id") or "").strip()
    segment_kind = str(payload.get("segment_kind") or "").strip()
    terminal_node_type = str(payload.get("terminal_node_type") or "").strip()
    operation = str(payload.get("operation") or "").strip()
    segment_node_ids = _clean_text_list(payload.get("segment_node_ids"))
    wrapper_node_ids = _clean_text_list(payload.get("wrapper_node_ids"))
    post_node_ids = _clean_text_list(payload.get("post_node_ids"))
    cross_step_input_node_ids = _clean_text_list(payload.get("cross_step_input_node_ids"))
    source_step_ids = _clean_text_list(payload.get("source_step_ids"))
    parts: list[str] = []
    if step_id:
        parts.append(step_id)
    segment_label = operation or terminal_node_type or segment_kind
    if segment_label:
        parts.append(segment_label)
    if segment_node_ids:
        parts.append(f"segment={' -> '.join(segment_node_ids)}")
    if wrapper_node_ids:
        parts.append(f"wrapper={' -> '.join(wrapper_node_ids)}")
    if post_node_ids:
        parts.append(f"post={' -> '.join(post_node_ids)}")
    if cross_step_input_node_ids:
        parts.append(f"xstep={' -> '.join(cross_step_input_node_ids)}")
    if source_step_ids:
        parts.append(f"sources={' -> '.join(source_step_ids)}")
    if not parts:
        return None
    return " | ".join(parts)


def _expected_text_list(item: dict[str, Any], expected_key: str, fallback_key: str) -> list[str]:
    for payload in _candidate_payloads(item):
        normalized = normalize_text_list(payload.get(expected_key) or payload.get(fallback_key))
        if normalized:
            return normalized
    return []


def _candidate_payloads(item: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    raw_expected = item.get("expected")
    raw_metadata = item.get("metadata")
    expected: dict[str, Any] = raw_expected if isinstance(raw_expected, dict) else {}
    metadata: dict[str, Any] = raw_metadata if isinstance(raw_metadata, dict) else {}
    return item, expected, metadata


def _clean_text_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item).strip()]


def _not_required(reason: str) -> tuple[bool, dict[str, Any]]:
    return False, {"required": False, "evaluated": False, "reason": reason}


def _signature_match_detail(
    name: str,
    expected_set: set[str],
    observed_set: set[str],
) -> tuple[bool, dict[str, Any]]:
    matched = expected_set.issubset(observed_set)
    return matched, {
        "required": True,
        "evaluated": True,
        f"expected_{name}_signatures": sorted(expected_set),
        f"observed_{name}_signatures": sorted(observed_set),
        f"missing_{name}_signatures": sorted(expected_set - observed_set),
        f"extra_{name}_signatures": sorted(observed_set - expected_set),
        "comparison_mode": "expected_subset_of_observed",
        "reason": "matched" if matched else f"missing_expected_{name}_signatures",
    }
