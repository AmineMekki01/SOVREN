"""The builtin tool objects, keyed by the name the model calls them by.

Its own module because both the graph (agent tool binding, tools node) and the
workflow engine's tool step read it -- neither can own it without the other
importing back through it."""

from app.domains.agents.tools.coding import coding_workspace
from app.domains.agents.tools.builtins import read_skill, retrieve, web_search
from app.domains.agents.tools.analysis import execute_code, read_analysis_result
from app.domains.agents.tools.email import send_email
from app.domains.agents.tools.files import search_files, read_file_section
from app.domains.agents.tools.jira import create_jira_ticket, get_jira_ticket, get_my_jira_tickets

TOOL_REGISTRY = {
    "coding_workspace": coding_workspace,
    "retrieve": retrieve,
    "web_search": web_search,
    "create_jira_ticket": create_jira_ticket,
    "get_my_jira_tickets": get_my_jira_tickets,
    "get_jira_ticket": get_jira_ticket,
    "read_skill": read_skill,
    "execute_code": execute_code,
    "read_analysis_result": read_analysis_result,
    "send_email": send_email,
    "search_files": search_files,
    "read_file_section": read_file_section,
}
