"""Single assembly point for every API router. main.py mounts this at /api."""

from fastapi import APIRouter

from app.api.health import router as health_router
from app.domains.platform.routers.access_requests import router as access_requests_router
from app.domains.platform.routers.access_requests_staff import router as platform_access_requests_router
from app.domains.platform.routers.tenants import router as platform_tenants_router
from app.domains.platform.routers.usage import router as platform_usage_router
from app.domains.platform.routers.status import router as platform_status_router
from app.domains.platform.routers.llm_settings import router as platform_llm_settings_router
from app.domains.platform.routers.model_catalogue import router as model_catalogue_router
from app.domains.platform.routers.attachment_retention import router as platform_attachment_retention_router
from app.domains.support.routers.issue_reports_staff import router as platform_issue_reports_router
from app.domains.support.routers.issue_reports import router as issue_reports_router
from app.domains.identity.routers.auth import router as auth_router
from app.domains.chat.routers.conversations import router as conversations_router
from app.domains.chat.routers.folders import router as conversation_folders_router
from app.domains.chat.routers.projects import router as projects_router
from app.domains.chat.routers.sharing import router as conversation_sharing_router
from app.domains.identity.routers.users_me import router as users_me_router
from app.domains.chat.routers.chat import router as chat_router
from app.domains.chat.routers.uploads import router as chat_upload_router
from app.domains.chat.routers.ws import router as chat_ws_router
from app.domains.agents.routers.memory import router as agent_memory_router
from app.domains.agents.routers.admin import router as admin_agents_router
from app.domains.agents.routers.skills import router as admin_skills_router
from app.domains.agents.routers.tools import router as admin_tools_router
from app.domains.agents.routers.templates import router as admin_agent_templates_router
from app.domains.usage.routers.usage import router as admin_usage_router
from app.domains.notifications.routers.notifications import router as notifications_router
from app.domains.evals.routers.evals import router as agent_eval_router
from app.domains.agents.routers.workflows import catalog_router as workflow_catalog_router, router as agent_workflows_router
from app.domains.identity.routers.admin_users import router as admin_users_router
from app.domains.usage.routers.audit_log import router as admin_audit_log_router
from app.domains.usage.routers.status import router as admin_status_router
from app.domains.settings.routers.uploads import router as admin_upload_settings_router
from app.domains.settings.routers.llm import router as admin_llm_settings_router
from app.domains.settings.routers.llm_connections import router as admin_llm_connections_router
from app.domains.identity.routers.admin_sso import router as admin_sso_router
from app.domains.usage.routers.traces import router as admin_traces_router
from app.domains.knowledge.routers.sources import router as knowledge_sources_router
from app.domains.knowledge.routers.documents import router as knowledge_documents_router
from app.domains.chat.routers.feedback import router as feedback_router
from app.domains.connectors.routers.credentials import router as connector_credentials_router
from app.domains.connectors.routers.secrets import router as secrets_router
from app.domains.connectors.routers.browse import router as connector_browse_router
from app.domains.connectors.routers.mcp import router as connector_mcp_router
from app.domains.integrations.routers.slack import router as slack_integration_router
from app.domains.gateway.routers.gateway import router as gateway_router
from app.domains.gateway.routers.mcp import router as gateway_mcp_router
from app.domains.gateway.routers.admin import router as gateway_admin_router
from app.domains.coding.routers import router as coding_router
from app.domains.coding.local import router as local_coding_router
from app.domains.agents.routers.extensions import router as extensions_router

api_router = APIRouter()
for _r in (
    health_router, access_requests_router, platform_access_requests_router,
    platform_tenants_router, platform_usage_router, platform_status_router, platform_issue_reports_router,
    platform_llm_settings_router, platform_attachment_retention_router,
    issue_reports_router, auth_router,
    conversation_sharing_router, conversations_router,
    conversation_folders_router, projects_router, users_me_router, chat_router,
    chat_upload_router, chat_ws_router, agent_memory_router,
    admin_agents_router, admin_skills_router, admin_tools_router, admin_agent_templates_router,
    admin_usage_router, notifications_router, agent_eval_router, agent_workflows_router, workflow_catalog_router,
    admin_users_router, admin_audit_log_router, admin_status_router,
    admin_upload_settings_router, admin_llm_settings_router, admin_llm_connections_router, admin_sso_router,
    admin_traces_router, knowledge_sources_router, knowledge_documents_router, feedback_router,
    connector_credentials_router, secrets_router, connector_browse_router, connector_mcp_router,
    slack_integration_router,
    gateway_router, gateway_mcp_router, gateway_admin_router,
):
    api_router.include_router(_r)

api_router.include_router(coding_router)
api_router.include_router(model_catalogue_router)
api_router.include_router(local_coding_router)
api_router.include_router(extensions_router)
