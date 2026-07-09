"""LLM clients and shared style constants."""

from __future__ import annotations

import os

from dotenv import load_dotenv
from langchain_openai import ChatOpenAI

from agent.models import MAX_TOPOLOGY_REGENS, MIN_QUESTION_QUALITY, WRITING_STYLE

load_dotenv()

research_model = ChatOpenAI(
    model=os.getenv(
        "OPENAI_RESEARCH_MODEL",
        os.getenv("OPENAI_COMPARE_MODEL", os.getenv("OPENAI_MODEL", "gpt-4o")),
    ),
    temperature=0,
)

compare_model = ChatOpenAI(
    model=os.getenv("OPENAI_COMPARE_MODEL", os.getenv("OPENAI_MODEL", "gpt-4o")),
    temperature=0.2,
)

probe_model = ChatOpenAI(
    model=os.getenv(
        "OPENAI_PROBE_MODEL",
        os.getenv("OPENAI_COMPARE_MODEL", os.getenv("OPENAI_MODEL", "gpt-4o")),
    ),
    temperature=0.1,
)

article_model = ChatOpenAI(
    model=os.getenv(
        "OPENAI_ARTICLE_MODEL",
        os.getenv("OPENAI_COMPARE_MODEL", os.getenv("OPENAI_MODEL", "gpt-4o")),
    ),
    temperature=0.3,
)

__all__ = [
    "research_model",
    "compare_model",
    "probe_model",
    "article_model",
    "WRITING_STYLE",
    "MIN_QUESTION_QUALITY",
    "MAX_TOPOLOGY_REGENS",
]
