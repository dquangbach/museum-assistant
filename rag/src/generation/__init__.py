"""Generation layer (Gemini Interactions API + clean museum prompting)."""
from rag.src.generation.gemini_client import (
    DEFAULT_GEMINI_MODEL,
    DEFAULT_MAX_OUTPUT_TOKENS,
    DEFAULT_THINKING_LEVEL,
    GeminiClient,
)
from rag.src.generation.generator import RAGGenerator
from rag.src.generation.prompts import (
    NO_EVIDENCE_ANSWER,
    PROMPT_VERSION,
    SYSTEM_INSTRUCTION,
    build_context_xml,
    build_user_prompt,
    clean_answer_text,
    is_refusal_answer,
)

__all__ = [
    "DEFAULT_GEMINI_MODEL",
    "DEFAULT_MAX_OUTPUT_TOKENS",
    "DEFAULT_THINKING_LEVEL",
    "GeminiClient",
    "NO_EVIDENCE_ANSWER",
    "PROMPT_VERSION",
    "RAGGenerator",
    "SYSTEM_INSTRUCTION",
    "build_context_xml",
    "build_user_prompt",
    "clean_answer_text",
    "is_refusal_answer",
]
