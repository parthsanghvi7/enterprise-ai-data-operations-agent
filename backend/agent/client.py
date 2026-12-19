"""OpenAI client initialization."""

import os

from dotenv import load_dotenv
from openai import OpenAI


def create_openai_client(api_key: str | None = None) -> OpenAI:
    """
    Create an OpenAI client using an explicit key or environment variable.

    The API key is never hardcoded or logged.
    """

    load_dotenv()

    resolved_api_key = api_key or os.getenv("OPENAI_API_KEY")

    if not isinstance(resolved_api_key, str) or not resolved_api_key.strip():
        raise RuntimeError(
            "OPENAI_API_KEY is missing. Configure it in your local .env file."
        )

    return OpenAI(api_key=resolved_api_key.strip())
