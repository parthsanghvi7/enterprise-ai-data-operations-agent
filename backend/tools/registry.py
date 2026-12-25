"""Central registry and dispatcher for approved agent tools."""

from backend.tools.data_quality_tools import profile_patient_data
from backend.tools.review_queue_tools import list_pending_review_cases
from backend.tools.investigation_tools import investigate_review_case


TOOL_REGISTRY = {
    "profile_patient_data": {
        "description": (
            "Retrieve patient data-quality metrics and duplicate "
            "phone and email contact statistics. This operation "
            "is read-only."
        ),
        "parameters": {
            "type": "object",
            "properties": {},
            "required": [],
            "additionalProperties": False,
        },
        "function": profile_patient_data,
    },
    "list_pending_review_cases": {
        "description": (
            "Retrieve duplicate patient review cases awaiting "
            "human review, ordered from oldest to newest. "
            "This operation is read-only."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "limit": {
                    "type": "integer",
                    "description": (
                        "Maximum number of pending cases to retrieve. "
                        "Must be between 1 and 500."
                    ),
                }
            },
            "required": ["limit"],
            "additionalProperties": False,
        },
        "function": list_pending_review_cases,
    },
    "investigate_review_case": {
        "description": (
            "Investigate an existing duplicate patient review case using "
            "its saved investigation evidence and relevant healthcare MDM "
            "policies. Returns read-only evidence and policy excerpts. "
            "Does not make review decisions or modify patient records. "
            "Human approval is always required."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "review_case_id": {
                    "type": "integer",
                    "description": "Positive ID of an existing duplicate review case.",
                },
                "question": {
                    "type": "string",
                    "description": (
                        "A specific question about the review case or the "
                        "healthcare MDM policies relevant to its evidence. "
                        "Maximum 1000 characters."
                    ),
                },
            },
            "required": ["review_case_id", "question"],
            "additionalProperties": False,
        },
        "function": investigate_review_case,
    },
}


def get_tool_definitions() -> list[dict]:
    """
    Return tool descriptions and parameter schemas.

    Python function references are deliberately excluded.
    These definitions can later be adapted for the OpenAI API.
    """

    definitions = []

    for tool_name, tool_details in TOOL_REGISTRY.items():
        definitions.append({
            "name": tool_name,
            "description": tool_details["description"],
            "parameters": tool_details["parameters"],
        })

    return definitions


def execute_tool(tool_name: str, arguments: dict) -> dict:
    """
    Execute one explicitly registered tool.

    Unknown tools, invalid argument objects, missing required
    arguments, and unexpected arguments are rejected.
    """

    if not isinstance(tool_name, str) or not tool_name:
        raise ValueError("tool_name must be a nonempty string.")

    tool = TOOL_REGISTRY.get(tool_name)

    if tool is None:
        raise ValueError(f"Unknown tool: {tool_name}")

    if not isinstance(arguments, dict):
        raise ValueError("Tool arguments must be a dictionary.")

    parameter_schema = tool["parameters"]
    properties = parameter_schema["properties"]
    required = parameter_schema["required"]

    unexpected_arguments = set(arguments) - set(properties)

    if unexpected_arguments:
        raise ValueError(
            "Unexpected tool arguments: "
            + ", ".join(sorted(unexpected_arguments))
        )

    missing_arguments = set(required) - set(arguments)

    if missing_arguments:
        raise ValueError(
            "Missing required tool arguments: "
            + ", ".join(sorted(missing_arguments))
        )

    function = tool["function"]

    return function(**arguments)


def get_openai_tool_definitions() -> list[dict]:
    """
    Convert the internal tool registry into OpenAI Responses API format.

    Strict mode ensures the model's tool arguments follow
    the declared JSON schemas.
    """

    definitions = []

    for tool_name, tool_details in TOOL_REGISTRY.items():
        definitions.append({
            "type": "function",
            "name": tool_name,
            "description": tool_details["description"],
            "parameters": tool_details["parameters"],
            "strict": True,
        })

    return definitions
