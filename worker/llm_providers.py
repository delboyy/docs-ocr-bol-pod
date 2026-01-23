from abc import ABC, abstractmethod
from typing import Optional
import os


class LLMProvider(ABC):
    @abstractmethod
    def call(self, messages: list, **kwargs) -> str:
        pass


class OpenAIProvider(LLMProvider):
    def __init__(self, api_key: str, model: str = "gpt-4o-mini"):
        try:
            from openai import OpenAI
        except ImportError:
            raise ImportError("openai package not installed. Install with: pip install openai")
        
        self.client = OpenAI(api_key=api_key)
        self.model = model

    def call(self, messages: list, **kwargs) -> str:
        response = self.client.chat.completions.create(
            model=self.model,
            messages=messages,
            response_format={"type": "json_object"},
            **kwargs
        )
        return response.choices[0].message.content


class AnthropicProvider(LLMProvider):
    def __init__(self, api_key: str, model: str = "claude-3-5-haiku-20241022"):
        try:
            from anthropic import Anthropic
        except ImportError:
            raise ImportError("anthropic package not installed. Install with: pip install anthropic")
        
        self.client = Anthropic(api_key=api_key)
        self.model = model

    def call(self, messages: list, **kwargs) -> str:
        system_message = ""
        user_messages = []
        
        for msg in messages:
            if msg.get("role") == "system":
                system_message = msg.get("content", "")
            else:
                user_messages.append(msg)
        
        response = self.client.messages.create(
            model=self.model,
            system=system_message,
            messages=user_messages,
            max_tokens=4096,
            **kwargs
        )
        
        return response.content[0].text


def get_llm_provider(provider_name: str, api_key: Optional[str] = None, model: Optional[str] = None) -> LLMProvider:
    provider_name = provider_name.lower()
    
    if api_key is None:
        from worker.config import settings
        api_key = settings.LLM_API_KEY
    
    if model is None:
        from worker.config import settings
        model = settings.LLM_MODEL

    if provider_name == "openai":
        return OpenAIProvider(api_key=api_key, model=model)
    elif provider_name == "anthropic":
        return AnthropicProvider(api_key=api_key, model=model)
    else:
        raise ValueError(f"Unknown LLM provider: {provider_name}")


def is_llm_configured() -> bool:
    from worker.config import settings

    api_key = (settings.LLM_API_KEY or "").strip()
    if not api_key:
        return False
    if "..." in api_key or api_key.lower().startswith("your-"):
        return False
    return True
