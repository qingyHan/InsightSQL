"""验证仓库结构、架构边界和退役路径不会回流。"""

from __future__ import annotations

import sys
from pathlib import Path

from tools.ci.repository_structure_api import (
    _api_attachment_response_boundary_violations,
    _api_domain_resource_taxonomy_violations,
    _api_error_envelope_contract_violations,
    _api_export_path_taxonomy_violations,
    _api_identity_dependency_boundary_violations,
    _api_identity_test_naming_violations,
    _api_local_llm_status_field_naming_violations,
    _api_method_taxonomy_violations,
    _api_mount_prefix_contract_violations,
    _api_operation_id_violations,
    _api_path_naming_taxonomy_violations,
    _api_prefix_contract_violations,
    _api_route_owner_taxonomy_violations,
    _api_standard_doc_violations,
    _api_standard_guard_naming_violations,
    _api_tag_taxonomy_violations,
    _api_validation_command_contract_violations,
    _api_websocket_contract_violations,
    _frontend_api_service_coverage_violations,
    _frontend_api_service_openapi_violations,
    _frontend_generated_types_openapi_violations,
    _retired_api_literal_violations,
    _retired_openapi_path_violations,
)
from tools.ci.repository_structure_application import (
    _access_control_security_baseline_naming_violations,
    _background_task_current_failure_naming_violations,
    _insight_boundary_violations,
    _operational_current_copy_naming_violations,
    _planning_boundary_violations,
    _report_export_boundary_violations,
    _session_storage_current_naming_violations,
    _understanding_boundary_violations,
)
from tools.ci.repository_structure_backend import (
    _api_route_archive_packaging_violations,
    _api_route_cross_import_violations,
    _api_route_facade_alias_violations,
    _api_route_infrastructure_import_violations,
    _api_service_import_violations,
    _application_api_import_violations,
    _application_offline_artifact_boundary_violations,
    _application_service_import_violations,
    _backend_current_support_policy_naming_violations,
    _backend_generic_module_naming_violations,
    _datasource_schema_owner_violations,
    _domain_forbidden_layer_import_violations,
    _error_envelope_contract_naming_violations,
    _infrastructure_forbidden_layer_import_violations,
    _layer_service_import_violations,
    _llm_data_policy_current_contract_naming_violations,
    _llm_settings_alias_naming_violations,
    _monitoring_schema_owner_violations,
    _offline_api_route_import_violations,
    _offline_service_import_violations,
    _operation_schema_owner_violations,
    _query_contract_owner_violations,
    _query_service_facade_boundary_violations,
    _query_session_schema_owner_violations,
    _remaining_schema_owner_violations,
    _result_schema_owner_violations,
    _retired_route_builder_violations,
    _runtime_feedback_route_boundary_violations,
    _semantic_schema_owner_violations,
    _service_facade_current_naming_violations,
    _service_facade_violations,
    _service_inventory_violations,
    _system_runtime_route_boundary_violations,
    _system_schema_current_contract_naming_violations,
    _task_schema_owner_violations,
    _understanding_trace_contract_naming_violations,
)
from tools.ci.repository_structure_core import (
    ALLOWED_ROOTS,
    REQUIRED_FILES,
    _apps_generated_artifact_boundary_violations,
    _architecture_doc_violations,
    _candidate_files,
    _execution_plan_current_summary_violations,
    _formal_doc_violations,
    _is_forbidden,
    _plan_doc_violations,
    _root_name,
)
from tools.ci.repository_structure_evaluation import (
    _evaluation_backend_provider_naming_violations,
    _evaluation_contract_gate_current_naming_violations,
    _evaluation_current_baseline_naming_violations,
    _evaluation_current_dataset_naming_violations,
    _evaluation_current_entrypoint_violations,
    _evaluation_current_ir_wording_violations,
    _evaluation_layout_violations,
    _evaluation_release_scorecard_boundary_violations,
    _evaluation_report_metadata_current_naming_violations,
    _evaluation_runner_boundary_violations,
)
from tools.ci.repository_structure_frontend import (
    _frontend_api_call_boundary_violations,
    _frontend_feature_boundary_violations,
    _frontend_generated_type_boundary_violations,
    _frontend_identity_naming_violations,
)
from tools.ci.repository_structure_sql import (
    _domain_owner_callback_violations,
    _sql_compiler_context_boundary_violations,
    _sql_compiler_contract_boundary_violations,
    _sql_compiler_join_context_boundary_violations,
    _sql_compiler_node_policy_boundary_violations,
    _sql_compiler_selection_boundary_violations,
    _sql_compiler_specialized_sql_boundary_violations,
    _sql_compiler_target_boundary_violations,
    _sql_compiler_time_window_boundary_violations,
    _sql_compiler_window_boundary_violations,
    _sql_correction_repository_boundary_violations,
    _sql_current_fixture_naming_violations,
    _sql_generator_boundary_violations,
    _sql_identifier_callback_boundary_violations,
    _sql_llm_generation_boundary_violations,
    _sql_logical_average_step_boundary_violations,
    _sql_logical_base_step_boundary_violations,
    _sql_logical_parent_step_boundary_violations,
    _sql_logical_share_step_boundary_violations,
    _sql_logical_step_compiler_facade_boundary_violations,
    _sql_logical_step_context_boundary_violations,
    _sql_logical_window_step_boundary_violations,
    _sql_logical_wrapper_step_boundary_violations,
    _sql_order_policy_boundary_violations,
    _sql_repair_service_boundary_violations,
    _sql_repair_strategy_application_boundary_violations,
    _sql_runtime_loop_state_boundary_violations,
)
from tools.ci.repository_structure_tests import (
    _api_test_layout_violations,
    _application_test_layout_violations,
    _domain_test_layout_violations,
    _evaluation_test_layout_violations,
    _infrastructure_test_layout_violations,
    _modeling_served_model_id_naming_violations,
    _modeling_test_layout_violations,
    _query_runtime_test_layout_violations,
    _service_test_layout_violations,
    _unit_root_test_layout_violations,
)

ROOT = Path(__file__).resolve().parents[2]



def main() -> int:
    paths = _candidate_files()
    unknown_roots = sorted({_root_name(path) for path in paths} - ALLOWED_ROOTS)
    forbidden = sorted(path for path in paths if _is_forbidden(path))
    missing_required = sorted(path for path in REQUIRED_FILES if not (ROOT / path).is_file())
    formal_doc_violations = _formal_doc_violations(paths)
    architecture_doc_violations = _architecture_doc_violations()
    plan_doc_violations = _plan_doc_violations()
    execution_plan_current_summary = _execution_plan_current_summary_violations()
    apps_generated_artifacts = _apps_generated_artifact_boundary_violations()
    layer_service_imports = _layer_service_import_violations()
    domain_forbidden_layer_imports = _domain_forbidden_layer_import_violations()
    infrastructure_forbidden_layer_imports = (
        _infrastructure_forbidden_layer_import_violations()
    )
    application_service_imports = _application_service_import_violations()
    offline_service_imports = _offline_service_import_violations()
    application_api_imports = _application_api_import_violations()
    application_offline_artifact_boundaries = (
        _application_offline_artifact_boundary_violations()
    )
    api_service_imports = _api_service_import_violations()
    api_identity_dependencies = _api_identity_dependency_boundary_violations()
    api_identity_tests = _api_identity_test_naming_violations()
    api_route_cross_imports = _api_route_cross_import_violations()
    api_route_infrastructure_imports = _api_route_infrastructure_import_violations()
    api_route_archive_packaging = _api_route_archive_packaging_violations()
    api_route_facade_aliases = _api_route_facade_alias_violations()
    runtime_feedback_route_boundaries = _runtime_feedback_route_boundary_violations()
    system_runtime_route_boundaries = _system_runtime_route_boundary_violations()
    offline_api_route_imports = _offline_api_route_import_violations()
    backend_generic_module_naming = _backend_generic_module_naming_violations()
    operation_schema_owners = _operation_schema_owner_violations()
    query_contract_owners = _query_contract_owner_violations()
    semantic_schema_owners = _semantic_schema_owner_violations()
    result_schema_owners = _result_schema_owner_violations()
    query_session_schema_owners = _query_session_schema_owner_violations()
    task_schema_owners = _task_schema_owner_violations()
    monitoring_schema_owners = _monitoring_schema_owner_violations()
    remaining_schema_owners = _remaining_schema_owner_violations()
    datasource_schema_owners = _datasource_schema_owner_violations()
    llm_settings_alias_naming = _llm_settings_alias_naming_violations()
    llm_data_policy_current_contract_naming = (
        _llm_data_policy_current_contract_naming_violations()
    )
    error_envelope_contract_naming = _error_envelope_contract_naming_violations()
    understanding_trace_contract_naming = _understanding_trace_contract_naming_violations()
    backend_current_support_policy_naming = (
        _backend_current_support_policy_naming_violations()
    )
    system_schema_current_contract_naming = _system_schema_current_contract_naming_violations()
    api_test_layout = _api_test_layout_violations()
    retired_route_builders = _retired_route_builder_violations()
    service_facades = _service_facade_violations()
    service_facade_current_naming = _service_facade_current_naming_violations()
    service_inventory = _service_inventory_violations()
    query_service_facade_boundaries = _query_service_facade_boundary_violations()
    evaluation_layout = _evaluation_layout_violations(paths)
    evaluation_current_entrypoints = _evaluation_current_entrypoint_violations()
    evaluation_tests = _evaluation_test_layout_violations()
    unit_root_tests = _unit_root_test_layout_violations()
    domain_tests = _domain_test_layout_violations()
    service_tests = _service_test_layout_violations()
    infrastructure_tests = _infrastructure_test_layout_violations()
    application_tests = _application_test_layout_violations()
    query_runtime_tests = _query_runtime_test_layout_violations()
    modeling_tests = _modeling_test_layout_violations()
    modeling_served_model_id_naming = _modeling_served_model_id_naming_violations()
    evaluation_runner_boundaries = _evaluation_runner_boundary_violations()
    evaluation_release_scorecard_boundaries = _evaluation_release_scorecard_boundary_violations()
    evaluation_contract_gate_current_naming = (
        _evaluation_contract_gate_current_naming_violations()
    )
    evaluation_current_baseline_naming = _evaluation_current_baseline_naming_violations()
    evaluation_current_dataset_naming = _evaluation_current_dataset_naming_violations()
    evaluation_backend_provider_naming = _evaluation_backend_provider_naming_violations()
    evaluation_current_ir_wording = _evaluation_current_ir_wording_violations()
    evaluation_report_metadata_current_naming = (
        _evaluation_report_metadata_current_naming_violations()
    )
    sql_generator_boundaries = _sql_generator_boundary_violations()
    sql_correction_repository_boundaries = _sql_correction_repository_boundary_violations()
    sql_current_fixture_naming = _sql_current_fixture_naming_violations()
    sql_repair_service_boundaries = _sql_repair_service_boundary_violations()
    sql_repair_strategy_application_boundaries = (
        _sql_repair_strategy_application_boundary_violations()
    )
    sql_runtime_loop_state_boundaries = _sql_runtime_loop_state_boundary_violations()
    domain_owner_callbacks = _domain_owner_callback_violations()
    frontend_feature_boundaries = _frontend_feature_boundary_violations()
    frontend_api_call_boundaries = _frontend_api_call_boundary_violations()
    frontend_generated_type_boundaries = _frontend_generated_type_boundary_violations()
    frontend_identity_naming = _frontend_identity_naming_violations()
    frontend_generated_types_openapi = _frontend_generated_types_openapi_violations()
    frontend_api_service_openapi = _frontend_api_service_openapi_violations()
    frontend_api_service_coverage = _frontend_api_service_coverage_violations()
    api_prefix_contract = _api_prefix_contract_violations()
    api_mount_prefix_contract = _api_mount_prefix_contract_violations()
    retired_openapi_paths = _retired_openapi_path_violations()
    retired_api_literals = _retired_api_literal_violations()
    api_standard_doc = _api_standard_doc_violations()
    api_validation_commands = _api_validation_command_contract_violations()
    api_websocket_contract = _api_websocket_contract_violations()
    api_standard_guard_naming = _api_standard_guard_naming_violations()
    api_local_llm_status_field_naming = _api_local_llm_status_field_naming_violations()
    api_operation_ids = _api_operation_id_violations()
    api_route_owner_taxonomy = _api_route_owner_taxonomy_violations()
    api_domain_resource_taxonomy = _api_domain_resource_taxonomy_violations()
    api_error_envelope_contract = _api_error_envelope_contract_violations()
    api_attachment_response_boundaries = _api_attachment_response_boundary_violations()
    api_export_path_taxonomy = _api_export_path_taxonomy_violations()
    api_path_naming_taxonomy = _api_path_naming_taxonomy_violations()
    api_tag_taxonomy = _api_tag_taxonomy_violations()
    api_method_taxonomy = _api_method_taxonomy_violations()
    report_export_boundaries = _report_export_boundary_violations()
    session_storage_current_naming = _session_storage_current_naming_violations()
    background_task_current_failure_naming = (
        _background_task_current_failure_naming_violations()
    )
    operational_current_copy_naming = _operational_current_copy_naming_violations()
    access_control_security_baseline_naming = (
        _access_control_security_baseline_naming_violations()
    )
    understanding_boundaries = _understanding_boundary_violations()
    planning_boundaries = _planning_boundary_violations()
    sql_llm_generation_boundaries = _sql_llm_generation_boundary_violations()
    sql_compiler_context_boundaries = _sql_compiler_context_boundary_violations()
    sql_compiler_join_context_boundaries = _sql_compiler_join_context_boundary_violations()
    sql_compiler_target_boundaries = _sql_compiler_target_boundary_violations()
    sql_compiler_selection_boundaries = _sql_compiler_selection_boundary_violations()
    sql_compiler_time_window_boundaries = _sql_compiler_time_window_boundary_violations()
    sql_logical_step_context_boundaries = _sql_logical_step_context_boundary_violations()
    sql_logical_step_compiler_facade_boundaries = (
        _sql_logical_step_compiler_facade_boundary_violations()
    )
    sql_logical_base_step_boundaries = _sql_logical_base_step_boundary_violations()
    sql_logical_wrapper_step_boundaries = _sql_logical_wrapper_step_boundary_violations()
    sql_logical_window_step_boundaries = _sql_logical_window_step_boundary_violations()
    sql_logical_average_step_boundaries = _sql_logical_average_step_boundary_violations()
    sql_logical_share_step_boundaries = _sql_logical_share_step_boundary_violations()
    sql_logical_parent_step_boundaries = _sql_logical_parent_step_boundary_violations()
    sql_compiler_window_boundaries = _sql_compiler_window_boundary_violations()
    sql_order_policy_boundaries = _sql_order_policy_boundary_violations()
    sql_identifier_callback_boundaries = _sql_identifier_callback_boundary_violations()
    sql_compiler_node_policy_boundaries = _sql_compiler_node_policy_boundary_violations()
    sql_compiler_contract_boundaries = _sql_compiler_contract_boundary_violations()
    sql_compiler_specialized_sql_boundaries = (
        _sql_compiler_specialized_sql_boundary_violations()
    )
    insight_boundaries = _insight_boundary_violations()

    if (
        not unknown_roots
        and not forbidden
        and not missing_required
        and not formal_doc_violations
        and not architecture_doc_violations
        and not plan_doc_violations
        and not execution_plan_current_summary
        and not apps_generated_artifacts
        and not layer_service_imports
        and not domain_forbidden_layer_imports
        and not infrastructure_forbidden_layer_imports
        and not application_service_imports
        and not offline_service_imports
        and not application_api_imports
        and not application_offline_artifact_boundaries
        and not api_service_imports
        and not api_identity_dependencies
        and not api_identity_tests
        and not api_route_cross_imports
        and not api_route_infrastructure_imports
        and not api_route_archive_packaging
        and not api_route_facade_aliases
        and not runtime_feedback_route_boundaries
        and not system_runtime_route_boundaries
        and not offline_api_route_imports
        and not backend_generic_module_naming
        and not operation_schema_owners
        and not query_contract_owners
        and not semantic_schema_owners
        and not result_schema_owners
        and not query_session_schema_owners
        and not task_schema_owners
        and not monitoring_schema_owners
        and not remaining_schema_owners
        and not datasource_schema_owners
        and not llm_settings_alias_naming
        and not llm_data_policy_current_contract_naming
        and not error_envelope_contract_naming
        and not understanding_trace_contract_naming
        and not backend_current_support_policy_naming
        and not system_schema_current_contract_naming
        and not api_test_layout
        and not retired_route_builders
        and not service_facades
        and not service_facade_current_naming
        and not service_inventory
        and not query_service_facade_boundaries
        and not evaluation_layout
        and not evaluation_current_entrypoints
        and not evaluation_tests
        and not unit_root_tests
        and not domain_tests
        and not service_tests
        and not infrastructure_tests
        and not application_tests
        and not query_runtime_tests
        and not modeling_tests
        and not modeling_served_model_id_naming
        and not evaluation_runner_boundaries
        and not evaluation_release_scorecard_boundaries
        and not evaluation_contract_gate_current_naming
        and not evaluation_current_baseline_naming
        and not evaluation_current_dataset_naming
        and not evaluation_backend_provider_naming
        and not evaluation_current_ir_wording
        and not evaluation_report_metadata_current_naming
        and not sql_generator_boundaries
        and not sql_correction_repository_boundaries
        and not sql_current_fixture_naming
        and not sql_repair_service_boundaries
        and not sql_repair_strategy_application_boundaries
        and not sql_runtime_loop_state_boundaries
        and not domain_owner_callbacks
        and not frontend_feature_boundaries
        and not frontend_api_call_boundaries
        and not frontend_generated_type_boundaries
        and not frontend_identity_naming
        and not frontend_generated_types_openapi
        and not frontend_api_service_openapi
        and not frontend_api_service_coverage
        and not api_prefix_contract
        and not api_mount_prefix_contract
        and not retired_openapi_paths
        and not retired_api_literals
        and not api_standard_doc
        and not api_validation_commands
        and not api_websocket_contract
        and not api_standard_guard_naming
        and not api_local_llm_status_field_naming
        and not api_operation_ids
        and not api_route_owner_taxonomy
        and not api_domain_resource_taxonomy
        and not api_error_envelope_contract
        and not api_attachment_response_boundaries
        and not api_export_path_taxonomy
        and not api_path_naming_taxonomy
        and not api_tag_taxonomy
        and not api_method_taxonomy
        and not report_export_boundaries
        and not session_storage_current_naming
        and not background_task_current_failure_naming
        and not operational_current_copy_naming
        and not access_control_security_baseline_naming
        and not understanding_boundaries
        and not planning_boundaries
        and not sql_llm_generation_boundaries
        and not sql_compiler_context_boundaries
        and not sql_compiler_join_context_boundaries
        and not sql_compiler_target_boundaries
        and not sql_compiler_selection_boundaries
        and not sql_compiler_time_window_boundaries
        and not sql_logical_step_context_boundaries
        and not sql_logical_step_compiler_facade_boundaries
        and not sql_logical_base_step_boundaries
        and not sql_logical_wrapper_step_boundaries
        and not sql_logical_window_step_boundaries
        and not sql_logical_average_step_boundaries
        and not sql_logical_share_step_boundaries
        and not sql_logical_parent_step_boundaries
        and not sql_compiler_window_boundaries
        and not sql_order_policy_boundaries
        and not sql_identifier_callback_boundaries
        and not sql_compiler_node_policy_boundaries
        and not sql_compiler_contract_boundaries
        and not sql_compiler_specialized_sql_boundaries
        and not insight_boundaries
    ):
        print("[repository-structure] OK")
        return 0

    if unknown_roots:
        print("[repository-structure] Unexpected root entries:")
        for root in unknown_roots:
            print(f"  - {root}")

    if forbidden:
        print("[repository-structure] Forbidden files are visible to git:")
        for path in forbidden[:80]:
            print(f"  - {path}")
        if len(forbidden) > 80:
            print(f"  ... and {len(forbidden) - 80} more")

    if missing_required:
        print("[repository-structure] Required skeleton files are missing:")
        for path in missing_required:
            print(f"  - {path}")

    if formal_doc_violations:
        print("[repository-structure] Formal docs must live in approved docs/* roots:")
        for path in formal_doc_violations[:80]:
            print(f"  - {path}")
        if len(formal_doc_violations) > 80:
            print(f"  ... and {len(formal_doc_violations) - 80} more")

    if architecture_doc_violations:
        print("[repository-structure] Architecture docs must stay singular and current:")
        for violation in architecture_doc_violations:
            print(f"  - {violation}")

    if plan_doc_violations:
        print("[repository-structure] Plan docs must stay singular and current:")
        for violation in plan_doc_violations:
            print(f"  - {violation}")

    if execution_plan_current_summary:
        print("[repository-structure] Execution plan current summary naming regressed:")
        for violation in execution_plan_current_summary:
            print(f"  - {violation}")

    if apps_generated_artifacts:
        print("[repository-structure] Generated artifacts escaped into apps/:")
        for violation in apps_generated_artifacts[:80]:
            print(f"  - {violation}")
        if len(apps_generated_artifacts) > 80:
            print(f"  ... and {len(apps_generated_artifacts) - 80} more")

    if layer_service_imports:
        print("[repository-structure] Domain/infrastructure modules must not import app.services:")
        for violation in layer_service_imports[:80]:
            print(f"  - {violation}")
        if len(layer_service_imports) > 80:
            print(f"  ... and {len(layer_service_imports) - 80} more")

    if domain_forbidden_layer_imports:
        print("[repository-structure] Domain layer dependency direction regressed:")
        for violation in domain_forbidden_layer_imports[:80]:
            print(f"  - {violation}")
        if len(domain_forbidden_layer_imports) > 80:
            print(f"  ... and {len(domain_forbidden_layer_imports) - 80} more")

    if infrastructure_forbidden_layer_imports:
        print("[repository-structure] Infrastructure layer dependency direction regressed:")
        for violation in infrastructure_forbidden_layer_imports[:80]:
            print(f"  - {violation}")
        if len(infrastructure_forbidden_layer_imports) > 80:
            print(f"  ... and {len(infrastructure_forbidden_layer_imports) - 80} more")

    if application_service_imports:
        print("[repository-structure] Application modules must not import app.services:")
        for violation in application_service_imports[:80]:
            print(f"  - {violation}")
        if len(application_service_imports) > 80:
            print(f"  ... and {len(application_service_imports) - 80} more")

    if offline_service_imports:
        print("[repository-structure] Offline scripts/evaluation/modeling must not import app.services:")
        for violation in offline_service_imports[:80]:
            print(f"  - {violation}")
        if len(offline_service_imports) > 80:
            print(f"  ... and {len(offline_service_imports) - 80} more")

    if application_api_imports:
        print("[repository-structure] Application modules must not import app.api:")
        for violation in application_api_imports[:80]:
            print(f"  - {violation}")
        if len(application_api_imports) > 80:
            print(f"  ... and {len(application_api_imports) - 80} more")

    if application_offline_artifact_boundaries:
        print("[repository-structure] Application/offline artifact boundary regressed:")
        for violation in application_offline_artifact_boundaries[:80]:
            print(f"  - {violation}")
        if len(application_offline_artifact_boundaries) > 80:
            print(f"  ... and {len(application_offline_artifact_boundaries) - 80} more")

    if api_service_imports:
        print("[repository-structure] API modules must not import retired app.services:")
        for violation in api_service_imports[:80]:
            print(f"  - {violation}")
        if len(api_service_imports) > 80:
            print(f"  ... and {len(api_service_imports) - 80} more")

    if api_identity_dependencies:
        print("[repository-structure] API identity dependency naming regressed:")
        for violation in api_identity_dependencies[:80]:
            print(f"  - {violation}")
        if len(api_identity_dependencies) > 80:
            print(f"  ... and {len(api_identity_dependencies) - 80} more")

    if api_identity_tests:
        print("[repository-structure] API identity test naming regressed:")
        for violation in api_identity_tests[:80]:
            print(f"  - {violation}")
        if len(api_identity_tests) > 80:
            print(f"  ... and {len(api_identity_tests) - 80} more")

    if api_route_cross_imports:
        print("[repository-structure] API route modules must not import sibling route modules:")
        for violation in api_route_cross_imports[:80]:
            print(f"  - {violation}")
        if len(api_route_cross_imports) > 80:
            print(f"  ... and {len(api_route_cross_imports) - 80} more")

    if api_route_infrastructure_imports:
        print("[repository-structure] API route modules must not import infrastructure directly:")
        for violation in api_route_infrastructure_imports[:80]:
            print(f"  - {violation}")
        if len(api_route_infrastructure_imports) > 80:
            print(f"  ... and {len(api_route_infrastructure_imports) - 80} more")

    if api_route_archive_packaging:
        print("[repository-structure] API route modules must not assemble archive packages:")
        for violation in api_route_archive_packaging[:80]:
            print(f"  - {violation}")
        if len(api_route_archive_packaging) > 80:
            print(f"  ... and {len(api_route_archive_packaging) - 80} more")

    if api_route_facade_aliases:
        print("[repository-structure] API route modules exposed facade aliases:")
        for violation in api_route_facade_aliases[:80]:
            print(f"  - {violation}")
        if len(api_route_facade_aliases) > 80:
            print(f"  ... and {len(api_route_facade_aliases) - 80} more")

    if runtime_feedback_route_boundaries:
        print("[repository-structure] Runtime feedback route boundary regressed:")
        for violation in runtime_feedback_route_boundaries[:80]:
            print(f"  - {violation}")
        if len(runtime_feedback_route_boundaries) > 80:
            print(f"  ... and {len(runtime_feedback_route_boundaries) - 80} more")

    if system_runtime_route_boundaries:
        print("[repository-structure] System runtime route boundary regressed:")
        for violation in system_runtime_route_boundaries[:80]:
            print(f"  - {violation}")
        if len(system_runtime_route_boundaries) > 80:
            print(f"  ... and {len(system_runtime_route_boundaries) - 80} more")

    if offline_api_route_imports:
        print("[repository-structure] Offline/API route boundary regressed:")
        for violation in offline_api_route_imports[:80]:
            print(f"  - {violation}")
        if len(offline_api_route_imports) > 80:
            print(f"  ... and {len(offline_api_route_imports) - 80} more")

    if operation_schema_owners:
        print("[repository-structure] Operation DTO schema owner regressed:")
        for violation in operation_schema_owners[:80]:
            print(f"  - {violation}")
        if len(operation_schema_owners) > 80:
            print(f"  ... and {len(operation_schema_owners) - 80} more")

    if query_contract_owners:
        print("[repository-structure] Query/IR contract owner regressed:")
        for violation in query_contract_owners[:80]:
            print(f"  - {violation}")
        if len(query_contract_owners) > 80:
            print(f"  ... and {len(query_contract_owners) - 80} more")

    if semantic_schema_owners:
        print("[repository-structure] Semantic DTO schema owner regressed:")
        for violation in semantic_schema_owners[:80]:
            print(f"  - {violation}")
        if len(semantic_schema_owners) > 80:
            print(f"  ... and {len(semantic_schema_owners) - 80} more")

    if result_schema_owners:
        print("[repository-structure] Result DTO schema owner regressed:")
        for violation in result_schema_owners[:80]:
            print(f"  - {violation}")
        if len(result_schema_owners) > 80:
            print(f"  ... and {len(result_schema_owners) - 80} more")

    if query_session_schema_owners:
        print("[repository-structure] Query-session DTO schema owner regressed:")
        for violation in query_session_schema_owners[:80]:
            print(f"  - {violation}")
        if len(query_session_schema_owners) > 80:
            print(f"  ... and {len(query_session_schema_owners) - 80} more")

    if task_schema_owners:
        print("[repository-structure] Task DTO schema owner regressed:")
        for violation in task_schema_owners[:80]:
            print(f"  - {violation}")
        if len(task_schema_owners) > 80:
            print(f"  ... and {len(task_schema_owners) - 80} more")

    if monitoring_schema_owners:
        print("[repository-structure] Monitoring DTO schema owner regressed:")
        for violation in monitoring_schema_owners[:80]:
            print(f"  - {violation}")
        if len(monitoring_schema_owners) > 80:
            print(f"  ... and {len(monitoring_schema_owners) - 80} more")

    if remaining_schema_owners:
        print("[repository-structure] Remaining DTO schema owner regressed:")
        for violation in remaining_schema_owners[:80]:
            print(f"  - {violation}")
        if len(remaining_schema_owners) > 80:
            print(f"  ... and {len(remaining_schema_owners) - 80} more")

    if datasource_schema_owners:
        print("[repository-structure] Datasource DTO schema owner regressed:")
        for violation in datasource_schema_owners[:80]:
            print(f"  - {violation}")
        if len(datasource_schema_owners) > 80:
            print(f"  ... and {len(datasource_schema_owners) - 80} more")

    if llm_settings_alias_naming:
        print("[repository-structure] LLM settings alias naming regressed:")
        for violation in llm_settings_alias_naming[:80]:
            print(f"  - {violation}")
        if len(llm_settings_alias_naming) > 80:
            print(f"  ... and {len(llm_settings_alias_naming) - 80} more")

    if llm_data_policy_current_contract_naming:
        print("[repository-structure] LLM data policy current contract naming regressed:")
        for violation in llm_data_policy_current_contract_naming[:80]:
            print(f"  - {violation}")
        if len(llm_data_policy_current_contract_naming) > 80:
            print(f"  ... and {len(llm_data_policy_current_contract_naming) - 80} more")

    if error_envelope_contract_naming:
        print("[repository-structure] Error envelope contract naming regressed:")
        for violation in error_envelope_contract_naming[:80]:
            print(f"  - {violation}")
        if len(error_envelope_contract_naming) > 80:
            print(f"  ... and {len(error_envelope_contract_naming) - 80} more")

    if understanding_trace_contract_naming:
        print("[repository-structure] Understanding trace contract naming regressed:")
        for violation in understanding_trace_contract_naming[:80]:
            print(f"  - {violation}")
        if len(understanding_trace_contract_naming) > 80:
            print(f"  ... and {len(understanding_trace_contract_naming) - 80} more")

    if backend_current_support_policy_naming:
        print("[repository-structure] Backend current support policy naming regressed:")
        for violation in backend_current_support_policy_naming[:80]:
            print(f"  - {violation}")
        if len(backend_current_support_policy_naming) > 80:
            print(f"  ... and {len(backend_current_support_policy_naming) - 80} more")

    if system_schema_current_contract_naming:
        print("[repository-structure] System schema current contract naming regressed:")
        for violation in system_schema_current_contract_naming[:80]:
            print(f"  - {violation}")
        if len(system_schema_current_contract_naming) > 80:
            print(f"  ... and {len(system_schema_current_contract_naming) - 80} more")

    if api_test_layout:
        print("[repository-structure] API route tests escaped their boundary:")
        for violation in api_test_layout[:80]:
            print(f"  - {violation}")
        if len(api_test_layout) > 80:
            print(f"  ... and {len(api_test_layout) - 80} more")

    if retired_route_builders:
        print("[repository-structure] Retired API route builders came back:")
        for violation in retired_route_builders:
            print(f"  - {violation}")

    if api_mount_prefix_contract:
        print("[repository-structure] API mount prefix contract regressed:")
        for violation in api_mount_prefix_contract[:80]:
            print(f"  - {violation}")
        if len(api_mount_prefix_contract) > 80:
            print(f"  ... and {len(api_mount_prefix_contract) - 80} more")

    if retired_openapi_paths:
        print("[repository-structure] Retired public API paths came back:")
        for violation in retired_openapi_paths:
            print(f"  - {violation}")

    if retired_api_literals:
        print("[repository-structure] Retired public API path literals came back:")
        for violation in retired_api_literals[:80]:
            print(f"  - {violation}")
        if len(retired_api_literals) > 80:
            print(f"  ... and {len(retired_api_literals) - 80} more")

    if api_standard_doc:
        print("[repository-structure] API standard document drifted from OpenAPI:")
        for violation in api_standard_doc[:80]:
            print(f"  - {violation}")
        if len(api_standard_doc) > 80:
            print(f"  ... and {len(api_standard_doc) - 80} more")

    if api_validation_commands:
        print("[repository-structure] API validation commands drifted from project scripts:")
        for violation in api_validation_commands[:80]:
            print(f"  - {violation}")
        if len(api_validation_commands) > 80:
            print(f"  ... and {len(api_validation_commands) - 80} more")

    if api_websocket_contract:
        print("[repository-structure] API WebSocket contract regressed:")
        for violation in api_websocket_contract[:80]:
            print(f"  - {violation}")
        if len(api_websocket_contract) > 80:
            print(f"  ... and {len(api_websocket_contract) - 80} more")

    if api_standard_guard_naming:
        print("[repository-structure] API standard guard naming regressed:")
        for violation in api_standard_guard_naming[:80]:
            print(f"  - {violation}")
        if len(api_standard_guard_naming) > 80:
            print(f"  ... and {len(api_standard_guard_naming) - 80} more")

    if api_local_llm_status_field_naming:
        print("[repository-structure] Local LLM status API field naming regressed:")
        for violation in api_local_llm_status_field_naming[:80]:
            print(f"  - {violation}")
        if len(api_local_llm_status_field_naming) > 80:
            print(f"  ... and {len(api_local_llm_status_field_naming) - 80} more")

    if api_operation_ids:
        print("[repository-structure] OpenAPI operationIds must stay stable:")
        for violation in api_operation_ids[:80]:
            print(f"  - {violation}")
        if len(api_operation_ids) > 80:
            print(f"  ... and {len(api_operation_ids) - 80} more")

    if api_route_owner_taxonomy:
        print("[repository-structure] API route owner taxonomy regressed:")
        for violation in api_route_owner_taxonomy[:80]:
            print(f"  - {violation}")
        if len(api_route_owner_taxonomy) > 80:
            print(f"  ... and {len(api_route_owner_taxonomy) - 80} more")

    if api_domain_resource_taxonomy:
        print("[repository-structure] API domain resource taxonomy regressed:")
        for violation in api_domain_resource_taxonomy[:80]:
            print(f"  - {violation}")
        if len(api_domain_resource_taxonomy) > 80:
            print(f"  ... and {len(api_domain_resource_taxonomy) - 80} more")

    if api_error_envelope_contract:
        print("[repository-structure] API error envelope contract regressed:")
        for violation in api_error_envelope_contract[:80]:
            print(f"  - {violation}")
        if len(api_error_envelope_contract) > 80:
            print(f"  ... and {len(api_error_envelope_contract) - 80} more")

    if api_attachment_response_boundaries:
        print("[repository-structure] API attachment response boundary regressed:")
        for violation in api_attachment_response_boundaries[:80]:
            print(f"  - {violation}")
        if len(api_attachment_response_boundaries) > 80:
            print(f"  ... and {len(api_attachment_response_boundaries) - 80} more")

    if api_export_path_taxonomy:
        print("[repository-structure] API export path taxonomy regressed:")
        for violation in api_export_path_taxonomy[:80]:
            print(f"  - {violation}")
        if len(api_export_path_taxonomy) > 80:
            print(f"  ... and {len(api_export_path_taxonomy) - 80} more")

    if api_path_naming_taxonomy:
        print("[repository-structure] API path naming taxonomy regressed:")
        for violation in api_path_naming_taxonomy[:80]:
            print(f"  - {violation}")
        if len(api_path_naming_taxonomy) > 80:
            print(f"  ... and {len(api_path_naming_taxonomy) - 80} more")

    if api_tag_taxonomy:
        print("[repository-structure] API tag taxonomy regressed:")
        for violation in api_tag_taxonomy[:80]:
            print(f"  - {violation}")
        if len(api_tag_taxonomy) > 80:
            print(f"  ... and {len(api_tag_taxonomy) - 80} more")

    if api_method_taxonomy:
        print("[repository-structure] API method taxonomy regressed:")
        for violation in api_method_taxonomy[:80]:
            print(f"  - {violation}")
        if len(api_method_taxonomy) > 80:
            print(f"  ... and {len(api_method_taxonomy) - 80} more")

    if access_control_security_baseline_naming:
        print("[repository-structure] Access-control security baseline naming regressed:")
        for violation in access_control_security_baseline_naming[:80]:
            print(f"  - {violation}")
        if len(access_control_security_baseline_naming) > 80:
            print(f"  ... and {len(access_control_security_baseline_naming) - 80} more")

    if service_facades:
        print("[repository-structure] Retired service facades gained implementation logic:")
        for violation in service_facades[:80]:
            print(f"  - {violation}")
        if len(service_facades) > 80:
            print(f"  ... and {len(service_facades) - 80} more")

    if service_facade_current_naming:
        print("[repository-structure] Retired service facade naming regressed:")
        for violation in service_facade_current_naming[:80]:
            print(f"  - {violation}")
        if len(service_facade_current_naming) > 80:
            print(f"  ... and {len(service_facade_current_naming) - 80} more")

    if service_inventory:
        print("[repository-structure] Retired app.services directory reappeared:")
        for violation in service_inventory[:80]:
            print(f"  - {violation}")
        if len(service_inventory) > 80:
            print(f"  ... and {len(service_inventory) - 80} more")

    if backend_generic_module_naming:
        print("[repository-structure] Backend generic module names regressed:")
        for violation in backend_generic_module_naming[:80]:
            print(f"  - {violation}")
        if len(backend_generic_module_naming) > 80:
            print(f"  ... and {len(backend_generic_module_naming) - 80} more")

    if query_service_facade_boundaries:
        print("[repository-structure] QueryService facade boundaries regressed:")
        for violation in query_service_facade_boundaries[:80]:
            print(f"  - {violation}")
        if len(query_service_facade_boundaries) > 80:
            print(f"  ... and {len(query_service_facade_boundaries) - 80} more")

    if evaluation_layout:
        print("[repository-structure] Evaluation package layout regressed:")
        for violation in evaluation_layout[:80]:
            print(f"  - {violation}")
        if len(evaluation_layout) > 80:
            print(f"  ... and {len(evaluation_layout) - 80} more")

    if evaluation_current_entrypoints:
        print("[repository-structure] Evaluation entrypoint naming regressed:")
        for violation in evaluation_current_entrypoints[:80]:
            print(f"  - {violation}")
        if len(evaluation_current_entrypoints) > 80:
            print(f"  ... and {len(evaluation_current_entrypoints) - 80} more")

    if evaluation_tests:
        print("[repository-structure] Evaluation tests escaped their boundary:")
        for violation in evaluation_tests[:80]:
            print(f"  - {violation}")
        if len(evaluation_tests) > 80:
            print(f"  ... and {len(evaluation_tests) - 80} more")

    if unit_root_tests:
        print("[repository-structure] Unit tests escaped bounded test domains:")
        for violation in unit_root_tests[:80]:
            print(f"  - {violation}")
        if len(unit_root_tests) > 80:
            print(f"  ... and {len(unit_root_tests) - 80} more")

    if domain_tests:
        print("[repository-structure] Domain tests escaped their boundary:")
        for violation in domain_tests[:80]:
            print(f"  - {violation}")
        if len(domain_tests) > 80:
            print(f"  ... and {len(domain_tests) - 80} more")

    if service_tests:
        print("[repository-structure] Service tests escaped their boundary:")
        for violation in service_tests[:80]:
            print(f"  - {violation}")
        if len(service_tests) > 80:
            print(f"  ... and {len(service_tests) - 80} more")

    if infrastructure_tests:
        print("[repository-structure] Infrastructure tests escaped their boundary:")
        for violation in infrastructure_tests[:80]:
            print(f"  - {violation}")
        if len(infrastructure_tests) > 80:
            print(f"  ... and {len(infrastructure_tests) - 80} more")

    if application_tests:
        print("[repository-structure] Application tests escaped their boundary:")
        for violation in application_tests[:80]:
            print(f"  - {violation}")
        if len(application_tests) > 80:
            print(f"  ... and {len(application_tests) - 80} more")

    if query_runtime_tests:
        print("[repository-structure] Query runtime tests escaped their boundary:")
        for violation in query_runtime_tests[:80]:
            print(f"  - {violation}")
        if len(query_runtime_tests) > 80:
            print(f"  ... and {len(query_runtime_tests) - 80} more")

    if modeling_tests:
        print("[repository-structure] Modeling tests escaped their boundary:")
        for violation in modeling_tests[:80]:
            print(f"  - {violation}")
        if len(modeling_tests) > 80:
            print(f"  ... and {len(modeling_tests) - 80} more")

    if modeling_served_model_id_naming:
        print("[repository-structure] Modeling served model id naming regressed:")
        for violation in modeling_served_model_id_naming[:80]:
            print(f"  - {violation}")
        if len(modeling_served_model_id_naming) > 80:
            print(f"  ... and {len(modeling_served_model_id_naming) - 80} more")

    if evaluation_runner_boundaries:
        print("[repository-structure] Evaluation runner absorbed external responsibilities:")
        for violation in evaluation_runner_boundaries[:80]:
            print(f"  - {violation}")
        if len(evaluation_runner_boundaries) > 80:
            print(f"  ... and {len(evaluation_runner_boundaries) - 80} more")

    if evaluation_release_scorecard_boundaries:
        print("[repository-structure] Evaluation release scorecard naming regressed:")
        for violation in evaluation_release_scorecard_boundaries[:80]:
            print(f"  - {violation}")
        if len(evaluation_release_scorecard_boundaries) > 80:
            print(f"  ... and {len(evaluation_release_scorecard_boundaries) - 80} more")

    if evaluation_contract_gate_current_naming:
        print("[repository-structure] Evaluation contract gate naming regressed:")
        for violation in evaluation_contract_gate_current_naming[:80]:
            print(f"  - {violation}")
        if len(evaluation_contract_gate_current_naming) > 80:
            print(f"  ... and {len(evaluation_contract_gate_current_naming) - 80} more")

    if evaluation_current_baseline_naming:
        print("[repository-structure] Evaluation current baseline naming regressed:")
        for violation in evaluation_current_baseline_naming[:80]:
            print(f"  - {violation}")
        if len(evaluation_current_baseline_naming) > 80:
            print(f"  ... and {len(evaluation_current_baseline_naming) - 80} more")

    if evaluation_current_dataset_naming:
        print("[repository-structure] Evaluation current dataset naming regressed:")
        for violation in evaluation_current_dataset_naming[:80]:
            print(f"  - {violation}")
        if len(evaluation_current_dataset_naming) > 80:
            print(f"  ... and {len(evaluation_current_dataset_naming) - 80} more")

    if evaluation_backend_provider_naming:
        print("[repository-structure] Evaluation backend provider naming regressed:")
        for violation in evaluation_backend_provider_naming[:80]:
            print(f"  - {violation}")
        if len(evaluation_backend_provider_naming) > 80:
            print(f"  ... and {len(evaluation_backend_provider_naming) - 80} more")

    if evaluation_current_ir_wording:
        print("[repository-structure] Evaluation current IR wording regressed:")
        for violation in evaluation_current_ir_wording[:80]:
            print(f"  - {violation}")
        if len(evaluation_current_ir_wording) > 80:
            print(f"  ... and {len(evaluation_current_ir_wording) - 80} more")

    if evaluation_report_metadata_current_naming:
        print("[repository-structure] Evaluation report metadata current naming regressed:")
        for violation in evaluation_report_metadata_current_naming[:80]:
            print(f"  - {violation}")
        if len(evaluation_report_metadata_current_naming) > 80:
            print(f"  ... and {len(evaluation_report_metadata_current_naming) - 80} more")

    if sql_generator_boundaries:
        print("[repository-structure] SQL generator/compiler boundaries regressed:")
        for violation in sql_generator_boundaries[:80]:
            print(f"  - {violation}")
        if len(sql_generator_boundaries) > 80:
            print(f"  ... and {len(sql_generator_boundaries) - 80} more")

    if sql_correction_repository_boundaries:
        print("[repository-structure] SQL correction repository boundaries regressed:")
        for violation in sql_correction_repository_boundaries[:80]:
            print(f"  - {violation}")
        if len(sql_correction_repository_boundaries) > 80:
            print(f"  ... and {len(sql_correction_repository_boundaries) - 80} more")

    if sql_current_fixture_naming:
        print("[repository-structure] SQL current fixture naming regressed:")
        for violation in sql_current_fixture_naming[:80]:
            print(f"  - {violation}")
        if len(sql_current_fixture_naming) > 80:
            print(f"  ... and {len(sql_current_fixture_naming) - 80} more")

    if sql_repair_service_boundaries:
        print("[repository-structure] SQL repair service boundaries regressed:")
        for violation in sql_repair_service_boundaries[:80]:
            print(f"  - {violation}")
        if len(sql_repair_service_boundaries) > 80:
            print(f"  ... and {len(sql_repair_service_boundaries) - 80} more")

    if sql_repair_strategy_application_boundaries:
        print("[repository-structure] SQL repair strategy application boundaries regressed:")
        for violation in sql_repair_strategy_application_boundaries[:80]:
            print(f"  - {violation}")
        if len(sql_repair_strategy_application_boundaries) > 80:
            print(f"  ... and {len(sql_repair_strategy_application_boundaries) - 80} more")

    if sql_runtime_loop_state_boundaries:
        print("[repository-structure] SQL repair runtime state boundaries regressed:")
        for violation in sql_runtime_loop_state_boundaries[:80]:
            print(f"  - {violation}")
        if len(sql_runtime_loop_state_boundaries) > 80:
            print(f"  ... and {len(sql_runtime_loop_state_boundaries) - 80} more")

    if domain_owner_callbacks:
        print("[repository-structure] Domain modules regressed to owner callback storage:")
        for violation in domain_owner_callbacks[:80]:
            print(f"  - {violation}")
        if len(domain_owner_callbacks) > 80:
            print(f"  ... and {len(domain_owner_callbacks) - 80} more")

    if frontend_feature_boundaries:
        print("[repository-structure] Frontend feature boundaries regressed:")
        for violation in frontend_feature_boundaries[:80]:
            print(f"  - {violation}")
        if len(frontend_feature_boundaries) > 80:
            print(f"  ... and {len(frontend_feature_boundaries) - 80} more")

    if frontend_api_call_boundaries:
        print("[repository-structure] Frontend API call boundaries regressed:")
        for violation in frontend_api_call_boundaries[:80]:
            print(f"  - {violation}")
        if len(frontend_api_call_boundaries) > 80:
            print(f"  ... and {len(frontend_api_call_boundaries) - 80} more")

    if frontend_identity_naming:
        print("[repository-structure] Frontend identity naming regressed:")
        for violation in frontend_identity_naming[:80]:
            print(f"  - {violation}")
        if len(frontend_identity_naming) > 80:
            print(f"  ... and {len(frontend_identity_naming) - 80} more")

    if frontend_generated_type_boundaries:
        print("[repository-structure] Frontend generated API type boundary regressed:")
        for violation in frontend_generated_type_boundaries[:80]:
            print(f"  - {violation}")
        if len(frontend_generated_type_boundaries) > 80:
            print(f"  ... and {len(frontend_generated_type_boundaries) - 80} more")

    if frontend_generated_types_openapi:
        print("[repository-structure] Frontend generated API types drifted from OpenAPI:")
        for violation in frontend_generated_types_openapi[:80]:
            print(f"  - {violation}")
        if len(frontend_generated_types_openapi) > 80:
            print(f"  ... and {len(frontend_generated_types_openapi) - 80} more")

    if frontend_api_service_openapi:
        print("[repository-structure] Frontend API service drifted from OpenAPI:")
        for violation in frontend_api_service_openapi[:80]:
            print(f"  - {violation}")
        if len(frontend_api_service_openapi) > 80:
            print(f"  ... and {len(frontend_api_service_openapi) - 80} more")

    if frontend_api_service_coverage:
        print("[repository-structure] Frontend API service coverage regressed:")
        for violation in frontend_api_service_coverage[:80]:
            print(f"  - {violation}")
        if len(frontend_api_service_coverage) > 80:
            print(f"  ... and {len(frontend_api_service_coverage) - 80} more")

    if api_prefix_contract:
        print("[repository-structure] Application API prefix contract violations:")
        for violation in api_prefix_contract[:80]:
            print(f"  - {violation}")
        if len(api_prefix_contract) > 80:
            print(f"  ... and {len(api_prefix_contract) - 80} more")

    if report_export_boundaries:
        print("[repository-structure] Report export boundaries regressed:")
        for violation in report_export_boundaries[:80]:
            print(f"  - {violation}")
        if len(report_export_boundaries) > 80:
            print(f"  ... and {len(report_export_boundaries) - 80} more")

    if session_storage_current_naming:
        print("[repository-structure] Session storage current naming regressed:")
        for violation in session_storage_current_naming[:80]:
            print(f"  - {violation}")
        if len(session_storage_current_naming) > 80:
            print(f"  ... and {len(session_storage_current_naming) - 80} more")

    if background_task_current_failure_naming:
        print("[repository-structure] Background task failure naming regressed:")
        for violation in background_task_current_failure_naming[:80]:
            print(f"  - {violation}")
        if len(background_task_current_failure_naming) > 80:
            print(f"  ... and {len(background_task_current_failure_naming) - 80} more")

    if operational_current_copy_naming:
        print("[repository-structure] Operational guidance copy naming regressed:")
        for violation in operational_current_copy_naming[:80]:
            print(f"  - {violation}")
        if len(operational_current_copy_naming) > 80:
            print(f"  ... and {len(operational_current_copy_naming) - 80} more")

    if understanding_boundaries:
        print("[repository-structure] Understanding application boundaries regressed:")
        for violation in understanding_boundaries[:80]:
            print(f"  - {violation}")
        if len(understanding_boundaries) > 80:
            print(f"  ... and {len(understanding_boundaries) - 80} more")

    if planning_boundaries:
        print("[repository-structure] Planning application boundaries regressed:")
        for violation in planning_boundaries[:80]:
            print(f"  - {violation}")
        if len(planning_boundaries) > 80:
            print(f"  ... and {len(planning_boundaries) - 80} more")

    if sql_llm_generation_boundaries:
        print("[repository-structure] SQL LLM generation boundaries regressed:")
        for violation in sql_llm_generation_boundaries[:80]:
            print(f"  - {violation}")
        if len(sql_llm_generation_boundaries) > 80:
            print(f"  ... and {len(sql_llm_generation_boundaries) - 80} more")

    if sql_compiler_context_boundaries:
        print("[repository-structure] SQL compiler context boundaries regressed:")
        for violation in sql_compiler_context_boundaries[:80]:
            print(f"  - {violation}")
        if len(sql_compiler_context_boundaries) > 80:
            print(f"  ... and {len(sql_compiler_context_boundaries) - 80} more")

    if sql_compiler_join_context_boundaries:
        print("[repository-structure] SQL compiler join context boundaries regressed:")
        for violation in sql_compiler_join_context_boundaries[:80]:
            print(f"  - {violation}")
        if len(sql_compiler_join_context_boundaries) > 80:
            print(f"  ... and {len(sql_compiler_join_context_boundaries) - 80} more")

    if sql_compiler_target_boundaries:
        print("[repository-structure] SQL compiler target boundaries regressed:")
        for violation in sql_compiler_target_boundaries[:80]:
            print(f"  - {violation}")
        if len(sql_compiler_target_boundaries) > 80:
            print(f"  ... and {len(sql_compiler_target_boundaries) - 80} more")

    if sql_compiler_selection_boundaries:
        print("[repository-structure] SQL compiler selection boundaries regressed:")
        for violation in sql_compiler_selection_boundaries[:80]:
            print(f"  - {violation}")
        if len(sql_compiler_selection_boundaries) > 80:
            print(f"  ... and {len(sql_compiler_selection_boundaries) - 80} more")

    if sql_compiler_time_window_boundaries:
        print("[repository-structure] SQL compiler time window boundaries regressed:")
        for violation in sql_compiler_time_window_boundaries[:80]:
            print(f"  - {violation}")
        if len(sql_compiler_time_window_boundaries) > 80:
            print(f"  ... and {len(sql_compiler_time_window_boundaries) - 80} more")

    if sql_logical_step_context_boundaries:
        print("[repository-structure] SQL logical step context boundaries regressed:")
        for violation in sql_logical_step_context_boundaries[:80]:
            print(f"  - {violation}")
        if len(sql_logical_step_context_boundaries) > 80:
            print(f"  ... and {len(sql_logical_step_context_boundaries) - 80} more")

    if sql_logical_step_compiler_facade_boundaries:
        print("[repository-structure] SQL logical step compiler facade boundaries regressed:")
        for violation in sql_logical_step_compiler_facade_boundaries[:80]:
            print(f"  - {violation}")
        if len(sql_logical_step_compiler_facade_boundaries) > 80:
            print(f"  ... and {len(sql_logical_step_compiler_facade_boundaries) - 80} more")

    if sql_logical_base_step_boundaries:
        print("[repository-structure] SQL logical base step boundaries regressed:")
        for violation in sql_logical_base_step_boundaries[:80]:
            print(f"  - {violation}")
        if len(sql_logical_base_step_boundaries) > 80:
            print(f"  ... and {len(sql_logical_base_step_boundaries) - 80} more")

    if sql_logical_wrapper_step_boundaries:
        print("[repository-structure] SQL logical wrapper step boundaries regressed:")
        for violation in sql_logical_wrapper_step_boundaries[:80]:
            print(f"  - {violation}")
        if len(sql_logical_wrapper_step_boundaries) > 80:
            print(f"  ... and {len(sql_logical_wrapper_step_boundaries) - 80} more")

    if sql_logical_window_step_boundaries:
        print("[repository-structure] SQL logical window step boundaries regressed:")
        for violation in sql_logical_window_step_boundaries[:80]:
            print(f"  - {violation}")
        if len(sql_logical_window_step_boundaries) > 80:
            print(f"  ... and {len(sql_logical_window_step_boundaries) - 80} more")

    if sql_logical_average_step_boundaries:
        print("[repository-structure] SQL logical average-threshold step boundaries regressed:")
        for violation in sql_logical_average_step_boundaries[:80]:
            print(f"  - {violation}")
        if len(sql_logical_average_step_boundaries) > 80:
            print(f"  ... and {len(sql_logical_average_step_boundaries) - 80} more")

    if sql_logical_share_step_boundaries:
        print("[repository-structure] SQL logical share-of-total step boundaries regressed:")
        for violation in sql_logical_share_step_boundaries[:80]:
            print(f"  - {violation}")
        if len(sql_logical_share_step_boundaries) > 80:
            print(f"  ... and {len(sql_logical_share_step_boundaries) - 80} more")

    if sql_logical_parent_step_boundaries:
        print("[repository-structure] SQL logical parent-limited step boundaries regressed:")
        for violation in sql_logical_parent_step_boundaries[:80]:
            print(f"  - {violation}")
        if len(sql_logical_parent_step_boundaries) > 80:
            print(f"  ... and {len(sql_logical_parent_step_boundaries) - 80} more")

    if sql_compiler_window_boundaries:
        print("[repository-structure] SQL compiler window boundaries regressed:")
        for violation in sql_compiler_window_boundaries[:80]:
            print(f"  - {violation}")
        if len(sql_compiler_window_boundaries) > 80:
            print(f"  ... and {len(sql_compiler_window_boundaries) - 80} more")

    if sql_order_policy_boundaries:
        print("[repository-structure] SQL order policy boundaries regressed:")
        for violation in sql_order_policy_boundaries[:80]:
            print(f"  - {violation}")
        if len(sql_order_policy_boundaries) > 80:
            print(f"  ... and {len(sql_order_policy_boundaries) - 80} more")

    if sql_identifier_callback_boundaries:
        print("[repository-structure] SQL identifier/order callback boundaries regressed:")
        for violation in sql_identifier_callback_boundaries[:80]:
            print(f"  - {violation}")
        if len(sql_identifier_callback_boundaries) > 80:
            print(f"  ... and {len(sql_identifier_callback_boundaries) - 80} more")

    if sql_compiler_node_policy_boundaries:
        print("[repository-structure] SQL compiler node policy boundaries regressed:")
        for violation in sql_compiler_node_policy_boundaries[:80]:
            print(f"  - {violation}")
        if len(sql_compiler_node_policy_boundaries) > 80:
            print(f"  ... and {len(sql_compiler_node_policy_boundaries) - 80} more")

    if sql_compiler_contract_boundaries:
        print("[repository-structure] SQL compiler contract boundaries regressed:")
        for violation in sql_compiler_contract_boundaries[:80]:
            print(f"  - {violation}")
        if len(sql_compiler_contract_boundaries) > 80:
            print(f"  ... and {len(sql_compiler_contract_boundaries) - 80} more")

    if sql_compiler_specialized_sql_boundaries:
        print("[repository-structure] SQL compiler specialized SQL boundaries regressed:")
        for violation in sql_compiler_specialized_sql_boundaries[:80]:
            print(f"  - {violation}")
        if len(sql_compiler_specialized_sql_boundaries) > 80:
            print(f"  ... and {len(sql_compiler_specialized_sql_boundaries) - 80} more")

    if insight_boundaries:
        print("[repository-structure] Insight application boundaries regressed:")
        for violation in insight_boundaries[:80]:
            print(f"  - {violation}")
        if len(insight_boundaries) > 80:
            print(f"  ... and {len(insight_boundaries) - 80} more")

    print(
        "\nSee docs/architecture/architecture.md for the target layout.",
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
