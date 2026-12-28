import os
from typing import Type, TypeVar

from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_groq import ChatGroq
from pydantic import BaseModel

load_dotenv()

T = TypeVar("T", bound=BaseModel)


def _groq_model() -> ChatGroq:
    return ChatGroq(
        model=os.environ["GROQ_MODEL"],
        api_key=os.environ["GROQ_API_KEY"],
        temperature=0,
        timeout=20,
        max_retries=1,
    )


def _gemini_model() -> ChatGoogleGenerativeAI:
    return ChatGoogleGenerativeAI(
        model=os.environ["GEMINI_MODEL"],
        google_api_key=os.environ["GEMINI_API_KEY"],
        temperature=0,
        timeout=20,
        max_retries=1,
    )


def get_structured_llm(schema: Type[T]):
    """Groq primary with Gemini fallback; structured output applied to each first."""
    primary = _groq_model().with_structured_output(schema)
    fallback = _gemini_model().with_structured_output(schema)
    return primary.with_fallbacks([fallback])
