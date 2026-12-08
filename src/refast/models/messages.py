"""Pydantic models for incoming WebSocket messages."""

from typing import Annotated, Any, Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, TypeAdapter
from pydantic.alias_generators import to_camel


class BaseMessage(BaseModel):
    """Base model for WebSocket messages with camelCase conversion."""

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
    )


class CallbackMessage(BaseMessage):
    """Payload for callback invocation."""

    type: Literal["callback"]
    callback_id: str
    data: dict[str, Any] = Field(default_factory=dict)
    event_data: dict[str, Any] = Field(default_factory=dict)


class StoreInitMessage(BaseMessage):
    """Payload for store initialization."""

    type: Literal["store_init"]
    data: dict[str, dict[str, Any]] = Field(default_factory=dict)
    path: str = "/"


class NavigateMessage(BaseMessage):
    """Payload for navigation."""

    type: Literal["navigate"]
    path: str = "/"


class EventMessage(BaseMessage):
    """Payload for custom event."""

    type: Literal["event"]
    event_type: str
    data: dict[str, Any] = Field(default_factory=dict)


class StoreSyncMessage(BaseMessage):
    """Payload for store synchronization."""

    type: Literal["store_sync"]
    data: dict[str, dict[str, Any]] = Field(default_factory=dict)


class SubscribeMessage(BaseMessage):
    """Payload for channel subscription."""

    type: Literal["subscribe"]
    channel: str = Field(validation_alias=AliasChoices("channel", "eventType", "event_type"))


class UnsubscribeMessage(BaseMessage):
    """Payload for channel unsubscription."""

    type: Literal["unsubscribe"]
    channel: str = Field(validation_alias=AliasChoices("channel", "eventType", "event_type"))


class PingMessage(BaseMessage):
    """Payload for client heartbeat ping."""

    type: Literal["ping"]
    ts: float | None = None


ClientMessage = Annotated[
    CallbackMessage
    | StoreInitMessage
    | NavigateMessage
    | EventMessage
    | StoreSyncMessage
    | SubscribeMessage
    | UnsubscribeMessage
    | PingMessage,
    Field(discriminator="type"),
]

client_message_adapter = TypeAdapter(ClientMessage)
