import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import BASE_DIR, settings
from app.db import get_session
from app.deps import owner_user
from app.models import Operator, OperatorDocument, OperatorUser

router = APIRouter(prefix="/operator/verification", tags=["operator-verification"])
PRIVATE = BASE_DIR / settings.private_dir          # NOT under /static, so never public
REQUIRED = ("id_front", "id_back", "kra_cert")
EDITABLE = ("pending", "rejected")
MAX_DOC = 10 * 1024 * 1024
SIGNATURES = {b"%PDF-": ("pdf", "application/pdf"),
              b"\x89PNG\r\n\x1a\n": ("png", "image/png"),
              b"\xff\xd8\xff": ("jpg", "image/jpeg")}


class DetailsIn(BaseModel):
    id_number: str = Field(pattern=r"^\d{7,8}$")
    kra_pin: str = Field(pattern=r"^[AaPp]\d{9}[A-Za-z]$")


async def _op(user: OperatorUser, session: AsyncSession) -> Operator:
    return await session.get(Operator, user.operator_id)


async def _docs(session: AsyncSession, operator_id):
    rows = await session.execute(
        select(OperatorDocument).where(OperatorDocument.operator_id == operator_id))
    return {d.doc_type: d for d in rows.scalars().all()}


@router.get("")
async def get_verification(user: OperatorUser = Depends(owner_user),
                           session: AsyncSession = Depends(get_session)):
    op = await _op(user, session)
    docs = await _docs(session, op.id)
    return {
        "status": op.status, "status_note": op.status_note,
        "id_number": op.id_number, "kra_pin": op.kra_pin,
        "editable": op.status in EDITABLE,
        "can_submit": op.status in EDITABLE and bool(op.id_number and op.kra_pin)
                      and all(t in docs for t in REQUIRED),
        "documents": [{"type": t, "id": str(docs[t].id), "status": docs[t].status,
                       "note": docs[t].note} if t in docs else {"type": t, "id": None}
                      for t in REQUIRED],
    }


@router.put("/details")
async def save_details(data: DetailsIn, user: OperatorUser = Depends(owner_user),
                       session: AsyncSession = Depends(get_session)):
    op = await _op(user, session)
    if op.status not in EDITABLE:
        raise HTTPException(409, "Details are locked while your account is under review")
    op.id_number, op.kra_pin = data.id_number, data.kra_pin.upper()
    await session.commit()
    return {"ok": True}


@router.post("/documents/{doc_type}")
async def upload_document(doc_type: str, file: UploadFile = File(),
                          user: OperatorUser = Depends(owner_user),
                          session: AsyncSession = Depends(get_session)):
    if doc_type not in REQUIRED:
        raise HTTPException(404)
    op = await _op(user, session)
    if op.status not in EDITABLE:
        raise HTTPException(409, "Documents are locked while your account is under review")
    data = await file.read(MAX_DOC + 1)
    if len(data) > MAX_DOC:
        raise HTTPException(413, "File too large. The maximum size is 10 MB.")
    kind = next((v for sig, v in SIGNATURES.items() if data.startswith(sig)), None)
    if kind is None:
        raise HTTPException(415, "Upload a PDF, JPG or PNG file")
    ext, ctype = kind

    folder = PRIVATE / str(op.id)
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{uuid.uuid4().hex}.{ext}"
    (folder / name).write_bytes(data)

    existing = (await _docs(session, op.id)).get(doc_type)
    if existing:
        (PRIVATE / existing.file_path).unlink(missing_ok=True)
        existing.file_path, existing.content_type = f"{op.id}/{name}", ctype
        existing.size_bytes, existing.status, existing.note = len(data), "pending", None
    else:
        session.add(OperatorDocument(operator_id=op.id, doc_type=doc_type,
                                     file_path=f"{op.id}/{name}", content_type=ctype,
                                     size_bytes=len(data)))
    await session.commit()
    return {"ok": True}


@router.get("/documents/{doc_id}/file")
async def download_document(doc_id: uuid.UUID, user: OperatorUser = Depends(owner_user),
                            session: AsyncSession = Depends(get_session)):
    d = await session.get(OperatorDocument, doc_id)
    if d is None or d.operator_id != user.operator_id:
        raise HTTPException(404)
    return FileResponse(PRIVATE / d.file_path, media_type=d.content_type,
                        filename=f"{d.doc_type}.{d.file_path.rsplit('.', 1)[-1]}",
                        headers={"X-Content-Type-Options": "nosniff"})


@router.post("/submit")
async def submit(user: OperatorUser = Depends(owner_user),
                 session: AsyncSession = Depends(get_session)):
    op = await _op(user, session)
    if op.status not in EDITABLE:
        raise HTTPException(409, "Already submitted")
    docs = await _docs(session, op.id)
    if not (op.id_number and op.kra_pin) or any(t not in docs for t in REQUIRED):
        raise HTTPException(422, "Add your ID number, KRA PIN and all three documents first")
    op.status, op.status_note, op.submitted_at = "in_review", None, datetime.now(timezone.utc)
    await session.commit()
    return {"ok": True}