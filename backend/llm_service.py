import os
from pathlib import Path

from dotenv import load_dotenv
from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    OpenAI,
    OpenAIError,
    RateLimitError,
)
from openai.types.chat import ChatCompletionMessageParam

load_dotenv(Path(__file__).with_name(".env"))

DEFAULT_BASE_URL = "https://api.groq.com/openai/v1"
DEFAULT_MODEL = "llama-3.3-70b-versatile"
REQUEST_TIMEOUT_SECONDS = 30.0


class LLMServiceError(RuntimeError):
    """Base error for a sanitized failure talking to the model service."""


class LLMConfigurationError(LLMServiceError):
    """The model service is missing valid configuration."""


class LLMUnavailableError(LLMServiceError):
    """The model service is temporarily unavailable or rate limited."""


class LLMTimeoutError(LLMServiceError):
    """The model service did not respond before the request timeout."""


def complete(messages: list[ChatCompletionMessageParam]) -> str:
    api_key = os.getenv("LLM_API_KEY", "").strip()
    base_url = os.getenv("LLM_BASE_URL", DEFAULT_BASE_URL).strip()
    model = os.getenv("LLM_MODEL", DEFAULT_MODEL).strip()

    if not api_key:
        raise LLMConfigurationError("LLM_API_KEY is empty.")
    if not base_url.startswith(("https://", "http://")) or not model:
        raise LLMConfigurationError("LLM_BASE_URL and LLM_MODEL must be configured.")

    try:
        with OpenAI(
            api_key=api_key,
            base_url=base_url,
            timeout=REQUEST_TIMEOUT_SECONDS,
            max_retries=1,
        ) as client:
            response = client.chat.completions.create(
                model=model,
                messages=messages,
            )
    except APITimeoutError as error:
        raise LLMTimeoutError("The model request timed out.") from error
    except RateLimitError as error:
        raise LLMUnavailableError("The model service is rate limited.") from error
    except APIConnectionError as error:
        raise LLMUnavailableError("The model service could not be reached.") from error
    except APIStatusError as error:
        if error.status_code in (401, 403):
            raise LLMConfigurationError("The model service rejected its credentials.") from error
        if error.status_code == 429 or error.status_code >= 500:
            raise LLMUnavailableError("The model service is temporarily unavailable.") from error
        raise LLMServiceError("The model service rejected the request.") from error
    except OpenAIError as error:
        raise LLMServiceError("The model service returned an API error.") from error

    content = response.choices[0].message.content
    if not isinstance(content, str) or not content.strip():
        raise LLMServiceError("The model returned an empty response.")
    return content.strip()
