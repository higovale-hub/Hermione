"""Pydantic schemas for Alexa integration."""
from pydantic import BaseModel


class AlexaConversationRequest(BaseModel):
    type: str  # "LaunchRequest" | "IntentRequest" | "SessionEndedRequest"
    user_id: str = ""
    message: str | None = None
    session_id: str = ""
    locale: str = "pt-BR"
    person_name: str | None = None
    person_id: str | None = None
    access_token: str | None = None
    skill_id: str | None = None


class AlexaConversationResponse(BaseModel):
    response_text: str
    should_end_session: bool = False
    reprompt: str | None = None
    card: dict | None = None


class AlexaDiscoveryRequest(BaseModel):
    access_token: str | None = None
    skill_id: str | None = None


class AlexaSmartHomeControlRequest(BaseModel):
    device_id: str
    action: str
    params: dict = {}
    directive_type: str | None = None
    access_token: str | None = None
    skill_id: str | None = None


class AlexaSmartHomeControlResponse(BaseModel):
    success: bool
    endpoint_id: str
    payload: dict = {}


class AlexaSmartHomeStateRequest(BaseModel):
    device_id: str
    access_token: str | None = None
    skill_id: str | None = None


class AlexaDiscoveryResponse(BaseModel):
    endpoints: list[dict]
