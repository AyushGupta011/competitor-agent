"""Domain exceptions with zero framework dependencies."""


class DomainError(Exception):
    """Base error for domain rule violations."""


class EntityNotFoundError(DomainError):
    """Raised when a required domain entity does not exist."""


class ValidationRuleError(DomainError):
    """Raised when a domain invariant (e.g., missing citation or score bounds) is violated."""


class LLMRoutingError(DomainError):
    """Raised when all configured LLM providers in a chain fail."""


class LLMBadRequestError(DomainError):
    """Raised on 4xx client errors caused by malformed requests; must not trigger fallback."""
