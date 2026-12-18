"""API routes."""

from fastapi import APIRouter

from app.api.actions import router as actions_router
from app.api.alexa import router as alexa_router
from app.api.auth import router as auth_router
from app.api.conversation import router as conversation_router
from app.api.devices import router as devices_router
from app.api.integrations import router as integrations_router
from app.api.knowledge import router as knowledge_router
from app.api.llm_status import router as llm_router
from app.api.memories import router as memories_router
from app.api.notifications import router as notifications_router
from app.api.nutrition import router as nutrition_router
from app.api.persons import router as persons_router
from app.api.productivity import notes_router, reminders_router, tasks_router
from app.api.routines import router as routines_router
from app.api.telegram import router as telegram_router
from app.api.voice import router as voice_router

router = APIRouter()

router.include_router(actions_router, prefix="/actions", tags=["actions"])
router.include_router(alexa_router, prefix="/alexa", tags=["alexa"])
router.include_router(auth_router, prefix="/auth", tags=["auth"])
router.include_router(conversation_router, prefix="/conversation", tags=["conversation"])
router.include_router(devices_router, prefix="/devices", tags=["devices"])
router.include_router(integrations_router, prefix="/integrations", tags=["integrations"])
router.include_router(knowledge_router, prefix="/knowledge", tags=["knowledge"])
router.include_router(telegram_router, prefix="/integrations/telegram", tags=["telegram"])
router.include_router(llm_router)
router.include_router(memories_router, prefix="/memories", tags=["memories"])
router.include_router(notifications_router, prefix="/notifications", tags=["notifications"])
router.include_router(nutrition_router, prefix="/nutrition", tags=["nutrition"])
router.include_router(persons_router, prefix="/persons", tags=["persons"])
router.include_router(tasks_router, prefix="/tasks", tags=["tasks"])
router.include_router(reminders_router, prefix="/reminders", tags=["reminders"])
router.include_router(notes_router, prefix="/notes", tags=["notes"])
router.include_router(routines_router, prefix="/routines", tags=["routines"])
router.include_router(voice_router, prefix="/voice", tags=["voice"])
