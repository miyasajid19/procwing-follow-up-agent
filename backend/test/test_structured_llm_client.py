import unittest
from unittest.mock import MagicMock

from langchain_core.messages import HumanMessage
from pydantic import BaseModel, Field

from app.llm.client import StructuredLLMClient


class ExampleExtraction(BaseModel):
    value: str = Field(description="A value extracted from the input message.")


class StructuredLLMClientTests(unittest.TestCase):
    def test_invoke_binds_schema_and_returns_typed_result(self):
        expected = ExampleExtraction(value="extracted")
        runnable = MagicMock()
        runnable.invoke.return_value = expected

        client = object.__new__(StructuredLLMClient)
        client.model = MagicMock()
        client.model.with_structured_output.return_value = runnable

        result = client.invoke(
            schema=ExampleExtraction,
            messages=[HumanMessage(content="Extract the value.")],
        )

        self.assertIs(result, expected)
        client.model.with_structured_output.assert_called_once_with(
            ExampleExtraction, method="function_calling"
        )
        runnable.invoke.assert_called_once()

    def test_invoke_rejects_non_pydantic_schema(self):
        client = object.__new__(StructuredLLMClient)
        client.model = MagicMock()

        with self.assertRaises(TypeError):
            client.invoke(schema=dict, messages=[])


if __name__ == "__main__":
    unittest.main()
