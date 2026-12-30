"""Provider contracts. No configuration discovery, model selection or GPU scheduling."""
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Protocol


QUESTION_LIMIT = 2000
EXCERPT_LIMIT = 6000
REPLY_LIMIT = 8000
TOKEN_LIMIT = 1500


def _text(value: object, limit: int, *, optional: bool = False) -> bool:
    if type(value) is not str or len(value) > limit or "\x00" in value or (not optional and not value.strip()):
        return False
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _positive(*values: int) -> bool:
    return all(type(value) is int and value > 0 for value in values)


@dataclass(frozen=True, slots=True)
class InferenceRequest:
    """Only the human-selected brief and a generation bound cross this interface."""

    question: str = field(repr=False)
    excerpt: str = field(default="", repr=False)
    max_output_tokens: int = TOKEN_LIMIT

    def __post_init__(self):
        if (not _text(self.question, QUESTION_LIMIT) or not _text(self.excerpt, EXCERPT_LIMIT, optional=True)
                or not _positive(self.max_output_tokens) or self.max_output_tokens > TOKEN_LIMIT):
            raise ValueError("Invalid or oversized inference request.")


@dataclass(frozen=True, slots=True)
class InferenceCapabilities:
    max_question_chars: int = QUESTION_LIMIT
    max_excerpt_chars: int = EXCERPT_LIMIT
    max_output_tokens: int = TOKEN_LIMIT

    def __post_init__(self):
        if (not _positive(self.max_question_chars, self.max_output_tokens)
                or type(self.max_excerpt_chars) is not int or self.max_excerpt_chars < 0):
            raise ValueError("Invalid inference limits.")

    def supports(self, request: InferenceRequest) -> bool:
        return (type(request) is InferenceRequest and len(request.question) <= self.max_question_chars
                and len(request.excerpt) <= self.max_excerpt_chars
                and request.max_output_tokens <= self.max_output_tokens)


class InferenceProvider(Protocol):
    """A trusted adapter bound to one operator-configured destination."""

    @property
    def capabilities(self) -> InferenceCapabilities: ...

    def propose(self, request: InferenceRequest) -> str | None: ...


def propose_once(request: InferenceRequest, *, provider: InferenceProvider | None = None) -> str | None:
    """Called after human approval. Without an explicit adapter nothing is sent."""
    if provider is None or type(request) is not InferenceRequest:
        return None
    try:
        limits = provider.capabilities
        if type(limits) is not InferenceCapabilities or not limits.supports(request):
            return None
        reply = provider.propose(request)
    except Exception:
        # Adapter failures may contain credentials, prompts or raw provider errors.
        return None
    return reply.strip() if _text(reply, REPLY_LIMIT) else None


@dataclass(frozen=True, slots=True)
class ComputeRequest:
    """Required resources only. No workload, credentials, price or executable payload."""

    gpu_count: int
    memory_gib_per_gpu: int
    minutes: int

    def __post_init__(self):
        if not _positive(self.gpu_count, self.memory_gib_per_gpu, self.minutes):
            raise ValueError("Compute requirements must be positive integers.")


@dataclass(frozen=True, slots=True)
class ComputeCapabilities:
    gpu_count: int
    memory_gib_per_gpu: int
    max_minutes: int

    def __post_init__(self):
        if not _positive(self.gpu_count, self.memory_gib_per_gpu, self.max_minutes):
            raise ValueError("Compute limits must be positive integers.")

    def supports(self, request: ComputeRequest) -> bool:
        return (type(request) is ComputeRequest and request.gpu_count <= self.gpu_count
                and request.memory_gib_per_gpu <= self.memory_gib_per_gpu and request.minutes <= self.max_minutes)


def matching_compute(
    request: ComputeRequest, providers: Mapping[str, ComputeCapabilities] | None = None,
) -> tuple[str, ...]:
    """Compare local descriptions only. A match grants no permission or reservation."""
    if not providers:
        return ()
    return tuple(name for name, limits in providers.items()
                 if type(limits) is ComputeCapabilities and limits.supports(request))
