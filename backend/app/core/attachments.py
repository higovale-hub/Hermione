"""Attachment processing & multimodal conversation pipeline (Camera Photos, PDFs, Spreadsheets, Text)."""

from __future__ import annotations

import base64
import csv
import io
import logging
from pathlib import Path
import uuid
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from pydantic import BaseModel

from app.core.llm_provider import LLMRole, invoke_with_fallback, is_mock_mode
from app.core.nutrition_kb import retrieve_nutrition_context
from app.core.personality import build_default_prompt_with_mode

logger = logging.getLogger(__name__)

MAX_ATTACHMENT_BYTES = 15 * 1024 * 1024  # 15 MB
MAX_EXTRACTED_CHARS = 24_000
MAX_SPREADSHEET_ROWS = 200
MAX_IMAGE_DIMENSION = 1600

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
SPREADSHEET_EXTENSIONS = {".xlsx", ".xlsm", ".csv", ".tsv"}
PDF_EXTENSIONS = {".pdf"}
TEXT_EXTENSIONS = {".txt", ".md", ".json", ".log"}
ALLOWED_EXTENSIONS = IMAGE_EXTENSIONS | SPREADSHEET_EXTENSIONS | PDF_EXTENSIONS | TEXT_EXTENSIONS


class AttachmentError(ValueError):
    """Raised when an uploaded attachment is unsupported, empty, or too large."""


class ExtractedAttachment(BaseModel):
    """Normalized representation of an uploaded image or document."""

    filename: str
    kind: str  # image | pdf | spreadsheet | document
    mime_type: str
    size_bytes: int
    summary: str
    extracted_text: str = ""
    image_data_url: str | None = None


def _detect_kind(filename: str, content_type: str | None) -> tuple[str, str]:
    ext = Path(filename or "").suffix.lower()
    ctype = (content_type or "").lower().split(";")[0].strip()

    if ext in IMAGE_EXTENSIONS or ctype.startswith("image/"):
        mime = ctype if ctype.startswith("image/") else (
            "image/png" if ext == ".png" else "image/webp" if ext == ".webp" else "image/jpeg"
        )
        return "image", mime
    if ext in PDF_EXTENSIONS or ctype == "application/pdf":
        return "pdf", "application/pdf"
    if ext in SPREADSHEET_EXTENSIONS or "spreadsheet" in ctype or ctype in ("text/csv", "application/vnd.ms-excel"):
        return "spreadsheet", ctype or "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    if ext in TEXT_EXTENSIONS or ctype.startswith("text/") or ctype == "application/json":
        return "document", ctype or "text/plain"

    raise AttachmentError(
        f"Formato não suportado ('{ext or ctype or 'desconhecido'}'). "
        "Envie fotos (JPG, PNG, WEBP), PDFs, planilhas (XLSX, CSV) ou arquivos de texto (TXT, MD, JSON)."
    )


def _process_image(data: bytes, mime_type: str, filename: str) -> ExtractedAttachment:
    """Validate and optionally downscale camera photos to keep multimodal calls fast."""
    out_bytes = data
    out_mime = mime_type
    dims_desc = ""

    try:
        from PIL import Image, ImageOps

        with Image.open(io.BytesIO(data)) as img:
            img = ImageOps.exif_transpose(img)
            w, h = img.size
            dims_desc = f"{w}x{h}px"
            if max(w, h) > MAX_IMAGE_DIMENSION:
                img.thumbnail((MAX_IMAGE_DIMENSION, MAX_IMAGE_DIMENSION))
                w, h = img.size
                dims_desc = f"{w}x{h}px (otimizada)"
            rgb = img.convert("RGB")
            buf = io.BytesIO()
            rgb.save(buf, format="JPEG", quality=85, optimize=True)
            out_bytes = buf.getvalue()
            out_mime = "image/jpeg"
    except Exception as e:
        logger.debug("Pillow image optimization skipped for %s: %s", filename, e)

    b64 = base64.b64encode(out_bytes).decode("ascii")
    return ExtractedAttachment(
        filename=filename,
        kind="image",
        mime_type=out_mime,
        size_bytes=len(data),
        summary=f"Imagem {dims_desc}".strip(),
        image_data_url=f"data:{out_mime};base64,{b64}",
    )


def _extract_pdf(data: bytes, filename: str) -> ExtractedAttachment:
    """Extract text from all pages of an uploaded PDF."""
    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(data))
    except Exception as e:
        raise AttachmentError(f"Não consegui abrir o PDF '{filename}': {e}") from e

    total_pages = len(reader.pages)
    parts: list[str] = []
    char_count = 0

    for idx, page in enumerate(reader.pages, start=1):
        txt = (page.extract_text() or "").strip()
        if txt:
            block = f"[Página {idx}/{total_pages}]\n{txt}"
            parts.append(block)
            char_count += len(block)
            if char_count >= MAX_EXTRACTED_CHARS:
                break

    extracted = "\n\n".join(parts)[:MAX_EXTRACTED_CHARS]
    if not extracted.strip():
        extracted = (
            "[PDF sem texto selecionável — possivelmente um documento digitalizado/escaneado. "
            "Se for um exame impresso, tire uma foto direta pela câmera para análise visual.]"
        )

    return ExtractedAttachment(
        filename=filename,
        kind="pdf",
        mime_type="application/pdf",
        size_bytes=len(data),
        summary=f"PDF ({total_pages} página{'s' if total_pages != 1 else ''})",
        extracted_text=extracted,
    )


def _extract_spreadsheet(data: bytes, filename: str, mime_type: str) -> ExtractedAttachment:
    """Extract tables from XLSX or CSV/TSV spreadsheets."""
    ext = Path(filename or "").suffix.lower()

    if ext in (".csv", ".tsv") or mime_type == "text/csv":
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("latin-1", errors="replace")

        sample = text[:2048]
        delimiter = "\t" if ext == ".tsv" else (";" if sample.count(";") > sample.count(",") else ",")
        reader = csv.reader(io.StringIO(text), delimiter=delimiter)
        rows = []
        total_rows = 0
        for row in reader:
            total_rows += 1
            if len(rows) < MAX_SPREADSHEET_ROWS:
                cleaned = [cell.strip() for cell in row]
                if any(cleaned):
                    rows.append(" | ".join(cleaned))

        extracted = "\n".join(rows)[:MAX_EXTRACTED_CHARS]
        return ExtractedAttachment(
            filename=filename,
            kind="spreadsheet",
            mime_type="text/csv",
            size_bytes=len(data),
            summary=f"Planilha CSV ({total_rows} linhas)",
            extracted_text=extracted,
        )

    # Excel (.xlsx / .xlsm)
    import openpyxl

    try:
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as e:
        raise AttachmentError(f"Não consegui abrir a planilha Excel '{filename}': {e}") from e

    sections: list[str] = []
    sheet_names = list(wb.sheetnames)
    total_rows = 0
    char_count = 0

    try:
        for sheet_name in sheet_names[:6]:
            ws = wb[sheet_name]
            sheet_lines = [f"[Aba: {sheet_name}]"]
            rows_in_sheet = 0
            for row in ws.iter_rows(values_only=True):
                if all(cell is None or str(cell).strip() == "" for cell in row):
                    continue
                total_rows += 1
                rows_in_sheet += 1
                if rows_in_sheet <= MAX_SPREADSHEET_ROWS:
                    formatted = " | ".join("" if c is None else str(c).strip() for c in row)
                    sheet_lines.append(formatted)
            block = "\n".join(sheet_lines)
            sections.append(block)
            char_count += len(block)
            if char_count >= MAX_EXTRACTED_CHARS:
                break
    finally:
        wb.close()

    extracted = "\n\n".join(sections)[:MAX_EXTRACTED_CHARS]
    return ExtractedAttachment(
        filename=filename,
        kind="spreadsheet",
        mime_type=mime_type,
        size_bytes=len(data),
        summary=f"Planilha Excel ({len(sheet_names)} aba{'s' if len(sheet_names) != 1 else ''}, {total_rows} linhas)",
        extracted_text=extracted,
    )


def _extract_text_document(data: bytes, filename: str, mime_type: str) -> ExtractedAttachment:
    """Extract UTF-8/Latin-1 text documents."""
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("latin-1", errors="replace")

    extracted = text.strip()[:MAX_EXTRACTED_CHARS]
    return ExtractedAttachment(
        filename=filename,
        kind="document",
        mime_type=mime_type,
        size_bytes=len(data),
        summary=f"Documento de texto ({len(text)} caracteres)",
        extracted_text=extracted,
    )


def extract_attachment(
    data: bytes,
    filename: str,
    content_type: str | None = None,
) -> ExtractedAttachment:
    """Validate and extract an uploaded file (image, PDF, spreadsheet, or text)."""
    if not data:
        raise AttachmentError("O arquivo enviado está vazio.")
    if len(data) > MAX_ATTACHMENT_BYTES:
        mb = MAX_ATTACHMENT_BYTES // (1024 * 1024)
        raise AttachmentError(f"Arquivo excede o limite máximo de {mb} MB.")

    safe_name = Path(filename or "anexo").name
    kind, mime = _detect_kind(safe_name, content_type)

    if kind == "image":
        return _process_image(data, mime, safe_name)
    if kind == "pdf":
        return _extract_pdf(data, safe_name)
    if kind == "spreadsheet":
        return _extract_spreadsheet(data, safe_name, mime)
    return _extract_text_document(data, safe_name, mime)


async def process_message_with_attachment(
    *,
    file_bytes: bytes,
    filename: str,
    content_type: str | None,
    message: str,
    user_id: str,
    conversation_id: str | None = None,
) -> dict[str, Any]:
    """Process a user message together with an image, PDF, spreadsheet, or text attachment."""
    from app.core.agent import _load_recent_context
    from app.core.context import store_context_node

    attachment = extract_attachment(file_bytes, filename, content_type)
    if not conversation_id:
        conversation_id = str(uuid.uuid4())

    user_caption = (message or "").strip()
    if not user_caption:
        if attachment.kind == "image":
            user_caption = "Analise esta imagem com atenção e me diga os principais pontos relevantes."
        elif attachment.kind == "spreadsheet":
            user_caption = "Analise esta planilha, resuma os principais dados, totais e observações relevantes."
        else:
            user_caption = "Analise este arquivo e me apresente um resumo objetivo dos pontos principais."

    mode = "scientist"
    context = await _load_recent_context(user_id, conversation_id)

    # Build system prompt with Hermione's personality + Nutrition/TACO/TBCA/CFN grounding when relevant
    system_prompt = build_default_prompt_with_mode(mode)
    system_prompt += (
        "\n\nO usuário enviou um anexo para análise. "
        "Se for foto de prato/alimento ou rótulo nutricional, estime porções e composição com base na TACO/TBCA "
        "deixando claro que é uma estimativa visual. Se for exame laboratorial ou documento clínico, "
        "organize os achados de forma objetiva para apoiar o raciocínio (sem substituir diagnóstico médico). "
        "Se for planilha, traga números, somas, padrões e inconsistências encontrados."
    )

    combined_for_kb = f"{user_caption}\n{attachment.filename}\n{attachment.extracted_text[:1500]}"
    nutrition_ctx = retrieve_nutrition_context(combined_for_kb)
    if nutrition_ctx:
        system_prompt += nutrition_ctx

    # Self-training via uploaded documents (PDF, spreadsheets, text):
    # If user asks Hermione to learn/study/store the uploaded file, index it permanently in Knowledge Base!
    learned_doc_info: dict[str, Any] | None = None
    caption_lower = user_caption.lower()
    if attachment.extracted_text and any(
        kw in caption_lower
        for kw in ("aprenda", "estude", "consuma", "treine", "memorize", "salve na base", "base de conhecimento")
    ):
        try:
            from app.core.knowledge_service import ingest_knowledge_text

            learned_doc_info = await ingest_knowledge_text(
                user_id=user_id,
                title=attachment.filename,
                content=attachment.extracted_text,
                topic=attachment.kind,
                source_type="document",
            )
            system_prompt += (
                f"\n\n[CONHECIMENTO SALVO AUTOMATICAMENTE]: O conteúdo completo do arquivo "
                f"'{attachment.filename}' já foi indexado permanentemente na sua Base de Conhecimento "
                f"({learned_doc_info['chunks_indexed']} trechos). Confirme ao usuário que você aprendeu "
                "esse material e apresente um resumo organizado dos principais tópicos."
            )
        except Exception as exc:
            logger.debug("Attachment auto-learning skipped: %s", exc)

    if is_mock_mode():
        if attachment.kind == "image":
            reply = (
                f"📸 Recebi a imagem **{attachment.filename}** ({attachment.summary}). "
                f"Em modo mock não há modelo de visão ativo, mas o upload funcionou perfeitamente!"
            )
        else:
            preview = attachment.extracted_text[:300].replace("\n", " ")
            reply = (
                f"📎 Recebi **{attachment.filename}** ({attachment.summary}). "
                f"Trecho extraído: \"{preview}...\""
            )
    else:
        llm_messages: list[Any] = [SystemMessage(content=system_prompt)]
        for prev in context.get("messages", [])[-6:]:
            if isinstance(prev, dict):
                if prev.get("role") == "assistant":
                    llm_messages.append(AIMessage(content=prev.get("content", "")))
                elif prev.get("role") == "user":
                    llm_messages.append(HumanMessage(content=prev.get("content", "")))

        if attachment.kind == "image" and attachment.image_data_url:
            llm_messages.append(
                HumanMessage(
                    content=[
                        {
                            "type": "text",
                            "text": f"[Foto anexada: {attachment.filename} ({attachment.summary})]\n{user_caption}",
                        },
                        {
                            "type": "image_url",
                            "image_url": {"url": attachment.image_data_url},
                        },
                    ]
                )
            )
        else:
            llm_messages.append(
                HumanMessage(
                    content=(
                        f"[Arquivo anexado: {attachment.filename} — {attachment.summary}]\n"
                        f"Pedido do usuário: {user_caption}\n\n"
                        f"--- CONTEÚDO EXTRAÍDO DO ARQUIVO ---\n{attachment.extracted_text}\n"
                        f"--- FIM DO CONTEÚDO ---"
                    )
                )
            )

        try:
            response, provider = await invoke_with_fallback(
                LLMRole.CONVERSATION,
                llm_messages,
                max_tokens=1200,
            )
            context["llm_provider"] = provider.value
            reply = response.content if isinstance(response.content, str) else str(response.content)
        except Exception as e:
            logger.warning("Multimodal/attachment LLM failed: %s", e)
            if attachment.kind == "image":
                reply = (
                    f"Recebi sua foto **{attachment.filename}**, mas o provedor de IA ativo não conseguiu "
                    "processar a imagem agora. Tente novamente em instantes."
                )
            else:
                reply = (
                    f"Recebi o arquivo **{attachment.filename}** ({attachment.summary}), mas houve uma falha "
                    "ao analisar com a IA agora. Tente novamente em alguns instantes."
                )

    # Persist interaction to conversation history (Redis + Postgres)
    stored_user_msg = f"[📎 {attachment.filename}] {user_caption}"
    state = {
        "messages": [{"role": "user", "content": stored_user_msg}],
        "intent": "attachment",
        "context": context,
        "user_id": user_id,
        "conversation_id": conversation_id,
        "response": reply,
        "person_id": None,
        "person_name": None,
        "personality_mode": mode,
    }
    try:
        await store_context_node(state)
    except Exception as e:
        logger.debug("Non-fatal error storing attachment conversation context: %s", e)

    return {
        "content": reply,
        "conversation_id": conversation_id,
        "intent": "attachment",
        "personality_mode": mode,
        "attachment_name": attachment.filename,
        "attachment_type": attachment.kind,
        "attachment_summary": attachment.summary,
    }
