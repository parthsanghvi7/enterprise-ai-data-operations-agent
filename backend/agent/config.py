"""Configuration for the Enterprise AI Data Operations Agent."""

import os
from dataclasses import dataclass

from dotenv import load_dotenv


DEFAULT_MODEL = "gpt-4.1-mini"
DEFAULT_MAX_TOOL_ITERATIONS = 5


@dataclass(frozen=True)
class AgentSettings:
    """Application settings required by the AI agent."""

    model: str
    max_tool_iterations: int


def get_agent_settings() -> AgentSettings:
    """Load and validate agent settings from environment variables."""

    load_dotenv()

    model = os.getenv("OPENAI_MODEL", DEFAULT_MODEL).strip()

    if not model:
        raise ValueError("OPENAI_MODEL cannot be empty.")

    raw_max_iterations = os.getenv(
        "AGENT_MAX_TOOL_ITERATIONS",
        str(DEFAULT_MAX_TOOL_ITERATIONS),
    )

    try:
        max_iterations = int(raw_max_iterations)
    except (TypeError, ValueError) as error:
        raise ValueError(
            "AGENT_MAX_TOOL_ITERATIONS must be an integer."
        ) from error

    if not 1 <= max_iterations <= 20:
        raise ValueError(
            "AGENT_MAX_TOOL_ITERATIONS must be between 1 and 20."
        )

    return AgentSettings(
        model=model,
        max_tool_iterations=max_iterations,
    )
