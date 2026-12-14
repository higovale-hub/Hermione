"""Unit tests for camera photo & file attachment (PDF, Excel, CSV, text) processing."""

import io
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
import openpyxl
from PIL import Image
import pytest

from app.api.conversation import router as conversation_router
from app.core.attachments import (
    MAX_ATTACHMENT_BYTES,
    AttachmentError,
    extract_attachment,
    process_message_with_attachment,
)
from app.core.auth import get_current_user
from app.core.llm_provider import LLMProvider


def _make_sample_jpeg(width: int = 800, height: int = 600) -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", (width, height), color=(124, 58, 237))
    img.save(buf, format="JPEG")
    return buf.getvalue()


def _make_sample_xlsx() -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Plano Alimentar"
    ws.append(["Alimento", "Gramas", "Calorias"])
    ws.append(["Arroz tipo 1 cozido", 120, 153.6])
    ws.append(["Peito de frango grelhado", 150, 238.5])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


class TestAttachmentExtraction:
    """Tests for image, spreadsheet, PDF, and validation logic."""

    def test_extracts_and_resizes_camera_image(self):
        raw = _make_sample_jpeg(2400, 1800)
        extracted = extract_attachment(raw, "prato_almoco.jpg", "image/jpeg")
        assert extracted.kind == "image"
        assert extracted.image_data_url is not None
        assert extracted.image_data_url.startswith("data:image/jpeg;base64,")
        assert "otimizada" in extracted.summary

    def test_extracts_excel_xlsx_sheets_and_rows(self):
        raw = _make_sample_xlsx()
        extracted = extract_attachment(
            raw,
            "cardapio.xlsx",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        assert extracted.kind == "spreadsheet"
        assert "Plano Alimentar" in extracted.extracted_text
        assert "Arroz tipo 1 cozido" in extracted.extracted_text
        assert "238.5" in extracted.extracted_text

    def test_extracts_brazilian_semicolon_csv(self):
        csv_bytes = "Paciente;IMC;HbA1c\nMaria;23,4;5,8\nJoao;29,1;7,4\n".encode("utf-8")
        extracted = extract_attachment(csv_bytes, "pacientes.csv", "text/csv")
        assert extracted.kind == "spreadsheet"
        assert "Paciente | IMC | HbA1c" in extracted.extracted_text
        assert "Maria | 23,4 | 5,8" in extracted.extracted_text

    def test_rejects_unsupported_and_oversized_files(self):
        with pytest.raises(AttachmentError, match="não suportado"):
            extract_attachment(b"MZ...", "virus.exe", "application/octet-stream")

        with pytest.raises(AttachmentError, match="vazio"):
            extract_attachment(b"", "vazio.pdf", "application/pdf")

        with pytest.raises(AttachmentError, match="limite máximo"):
            extract_attachment(b"x" * (MAX_ATTACHMENT_BYTES + 1), "enorme.pdf", "application/pdf")


class TestAttachmentPipelineAndEndpoint:
    """Tests for multimodal LLM invocation and FastAPI POST /conversation/attachment."""

    @pytest.mark.asyncio
    async def test_image_sends_multimodal_message_with_image_url(self):
        raw = _make_sample_jpeg(640, 480)
        with (
            patch("app.core.attachments.is_mock_mode", return_value=False),
            patch("app.core.agent._load_recent_context", new_callable=AsyncMock, return_value={"messages": []}),
            patch("app.core.context.store_context_node", new_callable=AsyncMock),
            patch(
                "app.core.attachments.invoke_with_fallback",
                new_callable=AsyncMock,
                return_value=(MagicMock(content="Esse prato tem aproximadamente 450 kcal."), LLMProvider.OPENAI),
            ) as mock_invoke,
        ):
            res = await process_message_with_attachment(
                file_bytes=raw,
                filename="almoco.jpg",
                content_type="image/jpeg",
                message="Quantas calorias tem esse prato?",
                user_id="user-1",
            )

        assert res["attachment_type"] == "image"
        assert "450 kcal" in res["content"]
        sent_messages = mock_invoke.call_args[0][1]
        human_msg = sent_messages[-1]
        assert isinstance(human_msg.content, list)
        assert any(part.get("type") == "image_url" for part in human_msg.content)

    def test_attachment_endpoint_accepts_xlsx_and_returns_response(self):
        test_app = FastAPI()
        test_app.include_router(conversation_router, prefix="/conversation")
        test_app.dependency_overrides[get_current_user] = lambda: MagicMock(id="u-attach")

        with (
            patch("app.core.attachments.is_mock_mode", return_value=True),
            patch("app.core.agent._load_recent_context", new_callable=AsyncMock, return_value={"messages": []}),
            patch("app.core.context.store_context_node", new_callable=AsyncMock),
        ):
            client = TestClient(test_app)
            resp = client.post(
                "/conversation/attachment",
                files={
                    "file": (
                        "plano.xlsx",
                        _make_sample_xlsx(),
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    )
                },
                data={"content": "Resuma essa planilha"},
            )

        assert resp.status_code == 200
        body = resp.json()
        assert body["attachment_name"] == "plano.xlsx"
        assert body["attachment_type"] == "spreadsheet"
        assert "Arroz tipo 1 cozido" in body["content"]
