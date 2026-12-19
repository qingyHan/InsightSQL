from fastapi import APIRouter

from app.api.routes import (
    access_control,
    alerts,
    audit,
    auth,
    datasources,
    delivery_center,
    local_llm,
    monitor_rules,
    query_sessions,
    runtime_feedback,
    semantic,
    system_runtime,
    tasks,
    training_ops,
)

api_router = APIRouter()
api_router.include_router(auth.router, prefix="/auth", tags=["auth"])
api_router.include_router(datasources.router, prefix="/datasources", tags=["datasources"])
api_router.include_router(
    delivery_center.router, prefix="/delivery-center", tags=["delivery-center"]
)
api_router.include_router(access_control.router, prefix="/access-control", tags=["access-control"])
api_router.include_router(semantic.router, prefix="/semantic-models", tags=["semantic"])
api_router.include_router(query_sessions.router, prefix="/query-sessions", tags=["query-sessions"])
api_router.include_router(local_llm.router, prefix="/local-llm", tags=["local-llm"])
api_router.include_router(system_runtime.router, prefix="/system-runtime", tags=["system-runtime"])
api_router.include_router(
    runtime_feedback.router, prefix="/runtime-feedback", tags=["runtime-feedback"]
)
api_router.include_router(training_ops.router, prefix="/training-ops", tags=["training-ops"])
api_router.include_router(monitor_rules.router, prefix="/monitor-rules", tags=["monitor-rules"])
api_router.include_router(alerts.router, prefix="/alerts", tags=["alerts"])
api_router.include_router(audit.router, prefix="/audit", tags=["audit"])
api_router.include_router(tasks.router, prefix="/tasks", tags=["tasks"])
