from .base import AIProvider, Analysis
from .ollama import OllamaProvider
from .rules import RulesProvider


def choose_provider() -> AIProvider:
    """Ollama when it is running with the chosen model, otherwise plain rules."""
    ollama = OllamaProvider()
    return ollama if ollama.available() else RulesProvider()
