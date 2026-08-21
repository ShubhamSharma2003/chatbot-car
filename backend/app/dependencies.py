from __future__ import annotations

from functools import lru_cache

from .config import get_settings
from .llm import LLMService
from .repository import (
    LocalCarRepository,
    ResilientCarRepository,
    SupabaseCarRepository,
)
from .service import ChatService


@lru_cache
def get_repository():
    settings = get_settings()
    local = LocalCarRepository(settings.local_data_path)
    if settings.has_supabase and not settings.use_local_data:
        return ResilientCarRepository(
            primary=SupabaseCarRepository(
                settings.supabase_url or "",
                settings.supabase_service_role_key or "",
            ),
            fallback=local,
        )
    return local


@lru_cache
def get_chat_service() -> ChatService:
    settings = get_settings()
    return ChatService(
        get_repository(),
        LLMService(settings.openai_api_key, settings.openai_model),
    )
