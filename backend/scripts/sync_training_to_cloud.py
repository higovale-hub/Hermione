"""Sync local Hermione training datasets (JSON/JSONL/Markdown/Text) to Cloud RAG.

Indexes:
1. `backend/data/nutrition_knowledge.json` (curated clinical & sports nutrition topics)
2. `infra/ollama/nutrition_dataset.jsonl` (672+ TACO/TBCA/CFN Q&A pairs grouped by domain)
3. Any optional extra file paths passed via CLI (`--extra path1 path2 ...`)

Idempotent: skips sources whose title already exists in `knowledge_sources` for the user
(unless `--force` is passed).
"""

from __future__ import annotations

import argparse
import asyncio
from collections import defaultdict
import json
import logging
from pathlib import Path
import sys
from typing import Any

# Ensure `/app` (or `backend/`) is importable when executed as a standalone script
_BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from sqlalchemy import select

from app.core.knowledge_service import ingest_knowledge_text, list_knowledge_sources
from app.models.database import async_session
from app.models.user import User

logger = logging.getLogger(__name__)


def _classify_jsonl_topic(instruction: str) -> str:
    low = (instruction or "").lower()
    if "tbca" in low:
        return "TBCA/USP - Composição de Alimentos"
    if "taco" in low:
        return "TACO 4ª Edição - Composição de Alimentos"
    if "cfn" in low or "resolução" in low or "resolucao" in low or "código de ética" in low:
        return "CFN - Cartilhas e Legislação"
    if "substitui" in low or "equivalen" in low:
        return "Substituições Alimentares (TACO/TBCA)"
    if "imc" in low or "tmb" in low or "antropometr" in low or "mifflin" in low:
        return "Antropometria e Gasto Energético"
    return "Nutrição Clínica e Esportiva (Treinamento)"


def build_training_documents(
    *,
    nutrition_json_path: Path,
    nutrition_jsonl_path: Path,
    extra_paths: list[Path] | None = None,
) -> list[dict[str, str]]:
    """Convert local training artifacts into structured documents ready for `ingest_knowledge_text`."""
    docs: list[dict[str, str]] = []

    if nutrition_json_path.exists():
        raw = json.loads(nutrition_json_path.read_text(encoding="utf-8"))
        for topic in raw.get("topics", []):
            title = (topic.get("title") or topic.get("id") or "").strip()
            content = (topic.get("content") or "").strip()
            if not title or not content:
                continue
            keywords = ", ".join(topic.get("keywords") or [])
            full_text = f"# {title}\nPalavras-chave: {keywords}\n\n{content}"
            docs.append(
                {
                    "title": f"[Treinamento Nuvem] {title}",
                    "topic": "nutrição / treinamento",
                    "source_type": "training",
                    "content": full_text,
                    "summary": content[:260],
                }
            )

    if nutrition_jsonl_path.exists():
        grouped: dict[str, list[str]] = defaultdict(list)
        for line in nutrition_jsonl_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            msgs = row.get("messages") or []
            if msgs:
                user_msg = next((m.get("content", "") for m in msgs if m.get("role") == "user"), "").strip()
                asst_msg = next((m.get("content", "") for m in msgs if m.get("role") == "assistant"), "").strip()
            else:
                instr = (row.get("instruction") or "").strip()
                inp = (row.get("input") or "").strip()
                user_msg = f"{instr} — {inp}".strip(" —") if inp else instr
                asst_msg = (row.get("output") or "").strip()
            if not user_msg or not asst_msg:
                continue
            bucket = _classify_jsonl_topic(user_msg)
            grouped[bucket].append(f"## {user_msg}\n{asst_msg}")

        for bucket, entries in grouped.items():
            # Split large buckets into ~18k char parts so every chunk stays within MAX_CHUNKS_PER_SOURCE
            part_num = 1
            current_batch: list[str] = []
            current_len = 0
            for entry in entries:
                if current_batch and current_len + len(entry) > 16_000:
                    body = f"# {bucket} (Parte {part_num})\n\n" + "\n\n".join(current_batch)
                    docs.append(
                        {
                            "title": f"[Treinamento Nuvem] {bucket} — Parte {part_num}",
                            "topic": "nutrição / treinamento",
                            "source_type": "training",
                            "content": body,
                            "summary": f"{len(current_batch)} referências treinadas de {bucket}",
                        }
                    )
                    part_num += 1
                    current_batch = []
                    current_len = 0
                current_batch.append(entry)
                current_len += len(entry)
            if current_batch:
                suffix = f" — Parte {part_num}" if part_num > 1 else ""
                body = f"# {bucket}{suffix}\n\n" + "\n\n".join(current_batch)
                docs.append(
                    {
                        "title": f"[Treinamento Nuvem] {bucket}{suffix}",
                        "topic": "nutrição / treinamento",
                        "source_type": "training",
                        "content": body,
                        "summary": f"{len(current_batch)} referências treinadas de {bucket}",
                    }
                )

    for extra in extra_paths or []:
        if not extra.exists():
            continue
        text = extra.read_text(encoding="utf-8", errors="ignore").strip()
        if not text:
            continue
        docs.append(
            {
                "title": f"[Treinamento Nuvem] {extra.stem}",
                "topic": "treinamento personalizado",
                "source_type": "training",
                "content": text,
                "summary": text[:260],
            }
        )

    return docs


async def sync_to_cloud(
    *,
    emails: list[str] | None = None,
    nutrition_json_path: Path,
    nutrition_jsonl_path: Path,
    extra_paths: list[Path] | None = None,
    force: bool = False,
) -> dict[str, Any]:
    docs = build_training_documents(
        nutrition_json_path=nutrition_json_path,
        nutrition_jsonl_path=nutrition_jsonl_path,
        extra_paths=extra_paths,
    )
    async with async_session() as session:
        stmt = select(User)
        if emails:
            stmt = stmt.where(User.email.in_(emails))
        users = list((await session.execute(stmt)).scalars().all())

    report: dict[str, Any] = {"documents_prepared": len(docs), "users": {}}
    for user in users:
        uid = str(user.id)
        existing = {s["title"]: s for s in await list_knowledge_sources(uid)}
        created = 0
        skipped = 0
        chunks_total = 0
        for doc in docs:
            if not force and doc["title"] in existing:
                skipped += 1
                continue
            res = await ingest_knowledge_text(
                user_id=uid,
                title=doc["title"],
                content=doc["content"],
                topic=doc["topic"],
                source_type=doc["source_type"],
                summary=doc["summary"],
            )
            created += 1
            chunks_total += int(res.get("chunks_indexed") or 0)
        report["users"][user.email] = {
            "created": created,
            "skipped": skipped,
            "chunks_indexed": chunks_total,
        }
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Sync Hermione local training data to Cloud RAG")
    parser.add_argument("--email", action="append", dest="emails", help="Target user email (default: all users)")
    parser.add_argument("--nutrition-json", default=str(_BACKEND_DIR / "data" / "nutrition_knowledge.json"))
    parser.add_argument("--nutrition-jsonl", default=str(_BACKEND_DIR.parent / "infra" / "ollama" / "nutrition_dataset.jsonl"))
    parser.add_argument("--extra", nargs="*", default=[])
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    result = asyncio.run(
        sync_to_cloud(
            emails=args.emails,
            nutrition_json_path=Path(args.nutrition_json),
            nutrition_jsonl_path=Path(args.nutrition_jsonl),
            extra_paths=[Path(p) for p in args.extra],
            force=args.force,
        )
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
