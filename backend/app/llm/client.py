"""Reusable LangChain structured-output client for customer reply extraction."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import TypeVar

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from pydantic import BaseModel

from app.core.config import get_settings
from app.llm.prompts import SYSTEM_PROMPT, build_user_prompt
from app.llm.schemas import CustomerReplyAnalysis, ReplyAnalysis

SchemaT = TypeVar("SchemaT", bound=BaseModel)


class LLMConfigurationError(RuntimeError):
    """Raised when required model configuration is missing or invalid."""


class LLMRequestError(RuntimeError):
    """Raised when the model call fails or does not return the requested schema."""


@dataclass(frozen=True)
class LLMSettings:
    """Configuration for the OpenAI-compatible chat model."""

    base_url: str
    api_key: str
    model: str
    timeout_seconds: int = 45

    @classmethod
    def from_env(cls) -> LLMSettings:
        """Load model settings through the centralized application settings."""
        settings = get_settings()
        try:
            base_url, api_key, model = settings.require_llm_settings()
        except RuntimeError as exc:
            raise LLMConfigurationError(str(exc)) from exc

        return cls(
            base_url=base_url,
            api_key=api_key,
            model=model,
            timeout_seconds=settings.llm_timeout_seconds,
        )


class StructuredLLMClient:
    """Generic client that converts any Pydantic schema into a structured runnable."""

    def __init__(self, settings: LLMSettings | None = None):
        self.settings = settings or LLMSettings.from_env()
        self.model = ChatOpenAI(
            api_key=self.settings.api_key,
            base_url=self.settings.base_url,
            model=self.settings.model,
            timeout=self.settings.timeout_seconds,
            max_retries=2,
            temperature=0,
        )

    def invoke(
        self,
        *,
        schema: type[SchemaT],
        messages: Sequence[BaseMessage],
    ) -> SchemaT:
        """Invoke the model with a Pydantic schema and return its typed result."""
        if not isinstance(schema, type) or not issubclass(schema, BaseModel):
            raise TypeError("schema must be a Pydantic BaseModel class")

        try:
            structured_model = self.model.with_structured_output(
                schema,
                method="function_calling",
            )
            result = structured_model.invoke(list(messages))
        except Exception as exc:
            raise LLMRequestError(
                f"Structured LLM invocation failed: {type(exc).__name__}: {exc}"
            ) from exc

        if not isinstance(result, schema):
            raise LLMRequestError(
                "Structured LLM returned an unexpected result type: "
                f"expected {schema.__name__}, received {type(result).__name__}."
            )
        return result


class LLMClient(StructuredLLMClient):
    """Customer-reply extraction client used by the existing reply processor."""

    def analyze_reply(
        self,
        *,
        reply_text: str,
        invoice_no: str,
        invoice_amount: str,
        due_date: str,
        customer_name: str,
        current_date: str,
    ) -> ReplyAnalysis:
        """Extract a customer reply into the nested CustomerReplyAnalysis schema."""
        messages = [
            SystemMessage(content=SYSTEM_PROMPT),
            HumanMessage(
                content=build_user_prompt(
                    reply_text=reply_text,
                    invoice_no=invoice_no,
                    invoice_amount=invoice_amount,
                    due_date=due_date,
                    customer_name=customer_name,
                    current_date=current_date,
                )
            ),
        ]
        return self.invoke(schema=CustomerReplyAnalysis, messages=messages)
