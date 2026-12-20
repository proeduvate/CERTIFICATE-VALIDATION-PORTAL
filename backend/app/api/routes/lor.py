import base64
from datetime import date, datetime
import io

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas
from sqlalchemy import update
from sqlalchemy.orm import Session, load_only

from app.core.security import get_current_user, require_admin
from app.db.session import get_db
from app.models.intern import Intern
from app.models.lor import LOR
from app.models.user import User
from app.schemas.lor import (
    LorCanvasUploadRequest,
    LorCreateRequest,
    LorDetailResponse,
    LorFreezeRequest,
    LorListItem,
    LorUpdateRequest,
)
from app.utils.certificate_generator import generate_lor_number

router = APIRouter(prefix="/lors", tags=["LOR"])


def _format_ref_number(intern_id: int, custom_ref: str | None = None) -> str:
    if custom_ref and custom_ref.strip():
        return custom_ref.strip()
    return generate_lor_number(sequence_id=intern_id)


def _clean_ref_number(ref: str | None, intern_id: int) -> str:
    if not ref:
        return _format_ref_number(intern_id)
    val = ref.strip()
    # Strip any redundant prefix like "Ref N.o:" or "Ref No:" if present in stored value
    for prefix in ["Ref N.o:", "Ref No:", "Ref No.", "Ref N.o.", "Ref:"]:
        if val.lower().startswith(prefix.lower()):
            val = val[len(prefix):].strip()
    return val or _format_ref_number(intern_id)


@router.get("/", response_model=list[LorListItem])
def list_lors(
    q: str = Query("", max_length=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Letters of recommendation, one row per intern that has an issued letter.
    """
    # Defer all blob columns — list view only needs scalar fields
    query = db.query(Intern).options(load_only(
        Intern.id, Intern.name, Intern.intern_id, Intern.department, Intern.college,
        Intern.internship_role, Intern.domain, Intern.mentor, Intern.start_date,
        Intern.end_date, Intern.status, Intern.verification_status, Intern.lor,
        Intern.is_extended, Intern.verification_date,
    )).filter(
        Intern.lor.isnot(None),
        Intern.lor != "",
    )

    term = q.strip()
    if term:
        pattern = f"%{term}%"
        query = query.filter(
            Intern.name.ilike(pattern)
            | Intern.intern_id.ilike(pattern)
            | Intern.department.ilike(pattern),
        )

    interns = query.order_by(Intern.name.asc()).all()

    # Pre-fetch existing LOR records for quick issue_date / ref lookup
    intern_ids = [intern.id for intern in interns]
    lor_map = {}
    if intern_ids:
        lor_rows = (
            db.query(LOR)
            .options(load_only(
                LOR.id, LOR.intern_id, LOR.issue_date, LOR.reference_number,
                LOR.recipient_name, LOR.is_frozen,
            ))
            .filter(LOR.intern_id.in_(intern_ids))
            .all()
        )
        for lr in lor_rows:
            lor_map[lr.intern_id] = lr

    results = []
    for intern in interns:
        lor_rec = lor_map.get(intern.id)
        issue_d = (
            lor_rec.issue_date
            if lor_rec and lor_rec.issue_date
            else (intern.verification_date or intern.end_date or date.today())
        )
        ref_no = (
            lor_rec.reference_number
            if lor_rec and lor_rec.reference_number
            else (
                intern.lor
                if intern.lor and intern.lor.startswith("PRO/INT/LOR/")
                else _format_ref_number(intern.id)
            )
        )
        ref_no = _clean_ref_number(ref_no, intern.id)
        is_frozen = bool(lor_rec.is_frozen) if lor_rec else False
        recipient_name = (lor_rec.recipient_name if lor_rec and lor_rec.recipient_name else intern.name)

        results.append(
            LorListItem(
                intern_id=intern.id,
                intern_name=intern.name,
                intern_code=intern.intern_id,
                department=intern.department,
                college=intern.college,
                internship_role=intern.internship_role,
                domain=intern.domain or intern.internship_role,
                mentor=intern.mentor,
                start_date=intern.start_date,
                end_date=intern.end_date,
                status=intern.status,
                verification_status=intern.verification_status or "Pending",
                file_path=intern.lor,
                is_extended=intern.is_extended,
                reference_number=ref_no,
                recipient_name=recipient_name,
                issue_date=issue_d,
                is_frozen=is_frozen,
            )
        )

    return results


@router.post("/", response_model=LorDetailResponse, status_code=status.HTTP_201_CREATED)
def issue_lor(
    payload: LorCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """
    Issue an official Letter of Recommendation for an intern.
    """
    intern = (
        db.query(Intern)
        .options(load_only(
            Intern.id, Intern.name, Intern.intern_id, Intern.department, Intern.college,
            Intern.internship_role, Intern.domain, Intern.mentor, Intern.start_date,
            Intern.end_date, Intern.duration, Intern.mode, Intern.status,
            Intern.verification_status, Intern.is_extended, Intern.original_end_date,
            Intern.lor, Intern.lor_mime, Intern.verification_date,
        ))
        .filter(Intern.id == payload.intern_id)
        .first()
    )
    if not intern:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Intern record not found",
        )

    ref_number = _clean_ref_number(payload.reference_number, intern.id)
    issue_d = payload.issue_date or date.today()
    recipient = payload.recipient_name or intern.name

    # Process and convert base64 image data to A4 portrait PDF if provided
    pdf_bytes = None
    png_bytes = None
    if payload.image_data_url:
        raw_url = payload.image_data_url
        if "," in raw_url:
            raw_url = raw_url.split(",", 1)[1]
        try:
            png_bytes = base64.b64decode(raw_url)
            img_buf = io.BytesIO(png_bytes)
            pdf_buf = io.BytesIO()
            pdf_canvas = canvas.Canvas(pdf_buf, pagesize=A4)
            pdf_w, pdf_h = A4
            pdf_canvas.drawImage(ImageReader(img_buf), 0, 0, width=pdf_w, height=pdf_h)
            pdf_canvas.save()
            pdf_bytes = pdf_buf.getvalue()
            pdf_buf.close()
            img_buf.close()
        except Exception:
            pass

    intern.lor = f"/api/v1/lors/{intern.id}/download"
    if pdf_bytes:
        intern.lor_data = pdf_bytes
        intern.lor_mime = "application/pdf"

    # Maintain LOR table record
    lor_record = db.query(LOR).filter(LOR.intern_id == intern.id).first()
    if not lor_record:
        lor_record = LOR(
            intern_id=intern.id,
            issue_date=issue_d,
            issued_by=getattr(current_user, "email", "admin"),
            status="Issued",
            file_path=intern.lor,
            reference_number=ref_number,
            recipient_name=recipient,
            salutation=payload.salutation or "To Whom It May Concern,",
            paragraph1=payload.paragraph1,
            paragraph2=payload.paragraph2,
            paragraph3=payload.paragraph3,
            paragraph4=payload.paragraph4,
            image_data=png_bytes,
            file_data=pdf_bytes,
            file_mime_type="application/pdf" if pdf_bytes else None,
            file_name=f"{ref_number}.pdf",
            is_frozen=False,
        )
        db.add(lor_record)
    else:
        lor_record.issue_date = issue_d
        lor_record.issued_by = getattr(current_user, "email", "admin")
        lor_record.status = "Issued"
        lor_record.file_path = intern.lor
        lor_record.reference_number = ref_number
        lor_record.recipient_name = recipient
        if payload.salutation:
            lor_record.salutation = payload.salutation
        if payload.paragraph1:
            lor_record.paragraph1 = payload.paragraph1
        if payload.paragraph2:
            lor_record.paragraph2 = payload.paragraph2
        if payload.paragraph3:
            lor_record.paragraph3 = payload.paragraph3
        if payload.paragraph4:
            lor_record.paragraph4 = payload.paragraph4
        if pdf_bytes:
            lor_record.file_data = pdf_bytes
            lor_record.image_data = png_bytes
            lor_record.file_mime_type = "application/pdf"
            lor_record.file_name = f"{ref_number}.pdf"

    db.commit()
    db.refresh(lor_record)

    try:
        from app.core.cache import version_manager, cache_manager
        version_manager.bump_version("interns:list")
        version_manager.bump_version("lors:list")
        version_manager.bump_version("dashboard")
        version_manager.bump_version("verification")
        cache_manager._purge_files("interns", prefix="list_")
        cache_manager._purge_files("lors", prefix="list_")
        cache_manager._purge_files("dashboard")
        cache_manager._purge_files("verification")
        version_manager.bump_entity("intern", intern.id)
        cache_manager._purge_files("interns", contains=f"_{intern.id}.")
    except Exception:
        pass

    return LorDetailResponse(
        id=lor_record.id,
        intern_id=intern.id,
        intern_name=intern.name,
        intern_code=intern.intern_id,
        department=intern.department,
        college=intern.college,
        domain=intern.domain or intern.internship_role,
        internship_role=intern.internship_role,
        start_date=intern.start_date,
        end_date=intern.end_date,
        duration=intern.duration,
        mode=intern.mode,
        status=intern.status,
        verification_status=intern.verification_status,
        is_extended=intern.is_extended,
        original_end_date=intern.original_end_date,
        reference_number=ref_number,
        recipient_name=recipient,
        issue_date=issue_d,
        salutation=lor_record.salutation or "To Whom It May Concern,",
        paragraph1=lor_record.paragraph1,
        paragraph2=lor_record.paragraph2,
        paragraph3=lor_record.paragraph3,
        paragraph4=lor_record.paragraph4,
        file_path=intern.lor,
        has_pdf=bool(lor_record.file_data or intern.lor_data),
        is_frozen=bool(lor_record.is_frozen),
    )


@router.get("/{intern_id}", response_model=LorDetailResponse)
def get_lor_detail(
    intern_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    intern = (
        db.query(Intern)
        .options(load_only(
            Intern.id, Intern.name, Intern.intern_id, Intern.department, Intern.college,
            Intern.internship_role, Intern.domain, Intern.mentor, Intern.start_date,
            Intern.end_date, Intern.duration, Intern.mode, Intern.status,
            Intern.verification_status, Intern.is_extended, Intern.original_end_date,
            Intern.lor, Intern.verification_date,
        ))
        .filter(Intern.id == intern_id)
        .first()
    )
    if not intern:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Intern record not found",
        )

    lor_rec = (
        db.query(LOR)
        .options(load_only(
            LOR.id, LOR.intern_id, LOR.issue_date, LOR.reference_number,
            LOR.recipient_name, LOR.salutation, LOR.paragraph1, LOR.paragraph2,
            LOR.paragraph3, LOR.paragraph4, LOR.file_path, LOR.is_frozen,
            LOR.file_mime_type, LOR.file_name,
        ))
        .filter(LOR.intern_id == intern.id)
        .first()
    )
    issue_d = (
        lor_rec.issue_date
        if lor_rec and lor_rec.issue_date
        else (intern.verification_date or intern.end_date or date.today())
    )
    ref_number = (
        lor_rec.reference_number
        if lor_rec and lor_rec.reference_number
        else (
            intern.lor
            if intern.lor and intern.lor.startswith("PRO/INT/LOR/")
            else _format_ref_number(intern.id)
        )
    )
    ref_number = _clean_ref_number(ref_number, intern.id)
    recipient = (lor_rec.recipient_name if lor_rec and lor_rec.recipient_name else intern.name)

    return LorDetailResponse(
        id=lor_rec.id if lor_rec else intern.id,
        intern_id=intern.id,
        intern_name=intern.name,
        intern_code=intern.intern_id,
        department=intern.department,
        college=intern.college,
        domain=intern.domain or intern.internship_role,
        internship_role=intern.internship_role,
        start_date=intern.start_date,
        end_date=intern.end_date,
        duration=intern.duration,
        mode=intern.mode,
        status=intern.status,
        verification_status=intern.verification_status,
        is_extended=intern.is_extended,
        original_end_date=intern.original_end_date,
        reference_number=ref_number,
        recipient_name=recipient,
        issue_date=issue_d,
        salutation=lor_rec.salutation if lor_rec and lor_rec.salutation else "To Whom It May Concern,",
        paragraph1=lor_rec.paragraph1 if lor_rec else None,
        paragraph2=lor_rec.paragraph2 if lor_rec else None,
        paragraph3=lor_rec.paragraph3 if lor_rec else None,
        paragraph4=lor_rec.paragraph4 if lor_rec else None,
        file_path=intern.lor,
        has_pdf=bool((lor_rec and lor_rec.file_data) or intern.lor_data),
        is_frozen=bool(lor_rec.is_frozen) if lor_rec else False,
    )


@router.put("/{intern_id}", response_model=LorDetailResponse)
def update_lor_content(
    intern_id: int,
    payload: LorUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    intern = (
        db.query(Intern)
        .options(load_only(
            Intern.id, Intern.name, Intern.intern_id, Intern.department, Intern.college,
            Intern.internship_role, Intern.domain, Intern.mentor, Intern.start_date,
            Intern.end_date, Intern.duration, Intern.mode, Intern.status,
            Intern.verification_status, Intern.is_extended, Intern.original_end_date,
            Intern.lor,
        ))
        .filter(Intern.id == intern_id)
        .first()
    )
    if not intern:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Intern record not found",
        )

    lor_rec = db.query(LOR).filter(LOR.intern_id == intern.id).first()
    if not lor_rec:
        lor_rec = LOR(
            intern_id=intern.id,
            issue_date=payload.issue_date or date.today(),
            issued_by=getattr(current_user, "email", "admin"),
            status="Issued",
            file_path=intern.lor or f"/api/v1/lors/{intern.id}/download",
            reference_number=_clean_ref_number(payload.reference_number, intern.id),
            recipient_name=payload.recipient_name or intern.name,
            salutation=payload.salutation or "To Whom It May Concern,",
            paragraph1=payload.paragraph1,
            paragraph2=payload.paragraph2,
            paragraph3=payload.paragraph3,
            paragraph4=payload.paragraph4,
            is_frozen=False,
        )
        db.add(lor_rec)
    else:
        if payload.issue_date:
            lor_rec.issue_date = payload.issue_date
        if payload.reference_number:
            lor_rec.reference_number = _clean_ref_number(payload.reference_number, intern.id)
        if payload.recipient_name:
            lor_rec.recipient_name = payload.recipient_name
        if payload.salutation is not None:
            lor_rec.salutation = payload.salutation
        if payload.paragraph1 is not None:
            lor_rec.paragraph1 = payload.paragraph1
        if payload.paragraph2 is not None:
            lor_rec.paragraph2 = payload.paragraph2
        if payload.paragraph3 is not None:
            lor_rec.paragraph3 = payload.paragraph3
        if payload.paragraph4 is not None:
            lor_rec.paragraph4 = payload.paragraph4

    if not intern.lor:
        intern.lor = f"/api/v1/lors/{intern.id}/download"

    db.commit()
    db.refresh(lor_rec)

    return LorDetailResponse(
        id=lor_rec.id,
        intern_id=intern.id,
        intern_name=intern.name,
        intern_code=intern.intern_id,
        department=intern.department,
        college=intern.college,
        domain=intern.domain or intern.internship_role,
        internship_role=intern.internship_role,
        start_date=intern.start_date,
        end_date=intern.end_date,
        duration=intern.duration,
        mode=intern.mode,
        status=intern.status,
        verification_status=intern.verification_status,
        is_extended=intern.is_extended,
        original_end_date=intern.original_end_date,
        reference_number=lor_rec.reference_number or _format_ref_number(intern.id),
        recipient_name=lor_rec.recipient_name or intern.name,
        issue_date=lor_rec.issue_date or date.today(),
        salutation=lor_rec.salutation or "To Whom It May Concern,",
        paragraph1=lor_rec.paragraph1,
        paragraph2=lor_rec.paragraph2,
        paragraph3=lor_rec.paragraph3,
        paragraph4=lor_rec.paragraph4,
        file_path=intern.lor,
        has_pdf=bool(lor_rec.file_data),
        is_frozen=bool(lor_rec.is_frozen),
    )


@router.post("/{intern_id}/freeze")
def freeze_lor(
    intern_id: int,
    payload: LorFreezeRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    intern = (
        db.query(Intern)
        .options(load_only(Intern.id, Intern.name, Intern.lor))
        .filter(Intern.id == intern_id)
        .first()
    )
    if not intern:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Intern record not found",
        )

    raw_url = payload.image_data_url
    if "," in raw_url:
        raw_url = raw_url.split(",", 1)[1]

    try:
        png_bytes = base64.b64decode(raw_url)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid base64 image data: {e}",
        )

    # Convert captured PNG image bytes to 1-page A4 portrait PDF
    img_buf = io.BytesIO(png_bytes)
    pdf_buf = io.BytesIO()
    pdf_canvas = canvas.Canvas(pdf_buf, pagesize=A4)
    pdf_w, pdf_h = A4
    pdf_canvas.drawImage(ImageReader(img_buf), 0, 0, width=pdf_w, height=pdf_h)
    pdf_canvas.save()

    pdf_bytes = pdf_buf.getvalue()
    pdf_buf.close()
    img_buf.close()

    lor_rec = db.query(LOR).filter(LOR.intern_id == intern.id).first()
    ref_no = _clean_ref_number(payload.reference_number, intern.id)

    if not lor_rec:
        lor_rec = LOR(
            intern_id=intern.id,
            issue_date=date.today(),
            issued_by=getattr(current_user, "email", "admin"),
            status="Issued",
            file_path=f"/api/v1/lors/{intern.id}/download",
            reference_number=ref_no,
            recipient_name=payload.recipient_name or intern.name,
            salutation=payload.salutation or "To Whom It May Concern,",
            paragraph1=payload.paragraph1,
            paragraph2=payload.paragraph2,
            paragraph3=payload.paragraph3,
            paragraph4=payload.paragraph4,
            image_data=png_bytes,
            file_data=pdf_bytes,
            file_mime_type="application/pdf",
            file_name=f"{ref_no}.pdf",
            is_frozen=True,
        )
        db.add(lor_rec)
    else:
        lor_rec.reference_number = ref_no
        if payload.recipient_name:
            lor_rec.recipient_name = payload.recipient_name
        if payload.salutation:
            lor_rec.salutation = payload.salutation
        if payload.paragraph1:
            lor_rec.paragraph1 = payload.paragraph1
        if payload.paragraph2:
            lor_rec.paragraph2 = payload.paragraph2
        if payload.paragraph3:
            lor_rec.paragraph3 = payload.paragraph3
        if payload.paragraph4:
            lor_rec.paragraph4 = payload.paragraph4

        lor_rec.image_data = png_bytes
        lor_rec.file_data = pdf_bytes
        lor_rec.file_mime_type = "application/pdf"
        lor_rec.file_name = f"{ref_no}.pdf"
        lor_rec.is_frozen = True
        lor_rec.file_path = f"/api/v1/lors/{intern.id}/download"

    # Also update Intern model so intern document viewer gets frozen PDF
    intern.lor = f"/api/v1/lors/{intern.id}/download"
    intern.lor_data = pdf_bytes
    intern.lor_mime = "application/pdf"

    db.commit()

    try:
        from app.core.cache import version_manager, cache_manager
        version_manager.bump_version("interns:list")
        version_manager.bump_version("lors:list")
        version_manager.bump_version("dashboard")
        version_manager.bump_version("verification")
        cache_manager._purge_files("interns", prefix="list_")
        cache_manager._purge_files("lors", prefix="list_")
        cache_manager._purge_files("dashboard")
        cache_manager._purge_files("verification")
        version_manager.bump_entity("intern", intern.id)
        cache_manager._purge_files("interns", contains=f"_{intern.id}.")
    except Exception:
        pass

    return {"message": "LOR frozen successfully!", "is_frozen": True}


@router.post("/{intern_id}/unfreeze")
def unfreeze_lor(
    intern_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    exists = db.query(Intern.id).filter(Intern.id == intern_id).scalar()
    if not exists:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Intern record not found",
        )

    # Bulk UPDATE — never reads blob columns back into Python
    db.execute(
        update(LOR)
        .where(LOR.intern_id == intern_id)
        .values(is_frozen=False, image_data=None, file_data=None)
    )
    db.commit()

    try:
        from app.core.cache import version_manager, cache_manager
        version_manager.bump_version("interns:list")
        version_manager.bump_version("lors:list")
        version_manager.bump_version("dashboard")
        version_manager.bump_version("verification")
        cache_manager._purge_files("interns", prefix="list_")
        cache_manager._purge_files("lors", prefix="list_")
        cache_manager._purge_files("dashboard")
        cache_manager._purge_files("verification")
        version_manager.bump_entity("intern", intern.id)
        cache_manager._purge_files("interns", contains=f"_{intern.id}.")
    except Exception:
        pass

    return {"message": "LOR unfrozen successfully!", "is_frozen": False}


@router.post("/{intern_id}/upload-canvas")
def upload_lor_canvas(
    intern_id: int,
    payload: LorCanvasUploadRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    intern = (
        db.query(Intern)
        .options(load_only(Intern.id, Intern.name, Intern.lor))
        .filter(Intern.id == intern_id)
        .first()
    )
    if not intern:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Intern record not found",
        )

    raw_url = payload.image_data_url
    if "," in raw_url:
        raw_url = raw_url.split(",", 1)[1]

    try:
        png_bytes = base64.b64decode(raw_url)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid base64 image data: {e}",
        )

    # Convert captured PNG image bytes to 1-page A4 portrait PDF
    img_buf = io.BytesIO(png_bytes)
    pdf_buf = io.BytesIO()
    pdf_canvas = canvas.Canvas(pdf_buf, pagesize=A4)
    pdf_w, pdf_h = A4
    pdf_canvas.drawImage(ImageReader(img_buf), 0, 0, width=pdf_w, height=pdf_h)
    pdf_canvas.save()

    pdf_bytes = pdf_buf.getvalue()
    pdf_buf.close()
    img_buf.close()

    intern.lor = f"/api/v1/lors/{intern.id}/download"
    intern.lor_data = pdf_bytes
    intern.lor_mime = "application/pdf"

    lor_rec = db.query(LOR).filter(LOR.intern_id == intern.id).first()
    ref_no = _clean_ref_number(payload.reference_number, intern.id)
    if not lor_rec:
        lor_rec = LOR(
            intern_id=intern.id,
            issue_date=date.today(),
            issued_by=getattr(current_user, "email", "admin"),
            status="Issued",
            file_path=intern.lor,
            reference_number=ref_no,
            recipient_name=intern.name,
            file_data=pdf_bytes,
            image_data=png_bytes,
            file_mime_type="application/pdf",
            file_name=f"{ref_no}.pdf",
        )
        db.add(lor_rec)
    else:
        lor_rec.file_path = intern.lor
        lor_rec.file_data = pdf_bytes
        lor_rec.image_data = png_bytes
        lor_rec.file_mime_type = "application/pdf"
        lor_rec.file_name = f"{ref_no}.pdf"

    db.commit()

    try:
        from app.core.cache import version_manager, cache_manager
        version_manager.bump_version("interns:list")
        version_manager.bump_version("lors:list")
        version_manager.bump_version("dashboard")
        version_manager.bump_version("verification")
        cache_manager._purge_files("interns", prefix="list_")
        cache_manager._purge_files("lors", prefix="list_")
        cache_manager._purge_files("dashboard")
        cache_manager._purge_files("verification")
        version_manager.bump_entity("intern", intern.id)
        cache_manager._purge_files("interns", contains=f"_{intern.id}.")
    except Exception:
        pass

    return {"message": "Captured LOR canvas successfully saved as PDF to DB!"}


@router.get("/{intern_id}/download")
def download_lor(
    intern_id: int,
    db: Session = Depends(get_db),
):
    # Only fetch lor, lor_data, lor_mime — the fields needed to serve the file
    intern = (
        db.query(Intern)
        .options(load_only(Intern.id, Intern.lor, Intern.lor_data, Intern.lor_mime))
        .filter(Intern.id == intern_id)
        .first()
    )
    if not intern or not intern.lor:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Letter of recommendation not found for this intern",
        )

    lor_rec = db.query(LOR).filter(LOR.intern_id == intern.id).first()
    ref_no = lor_rec.reference_number if lor_rec and lor_rec.reference_number else f"PRO_INT_LOR_{intern.id:03d}"
    ref_safe = ref_no.replace("/", "_").replace("\\", "_")
    filename = f"{ref_safe}.pdf"

    # 1. From LOR table binary
    if lor_rec and lor_rec.file_data:
        mime = lor_rec.file_mime_type or "application/pdf"
        return Response(
            content=bytes(lor_rec.file_data),
            media_type=mime,
            headers={"Content-Disposition": f'inline; filename="{filename}"'},
        )

    # 2. From intern.lor_data binary
    if intern.lor_data:
        mime = intern.lor_mime or "application/pdf"
        return Response(
            content=bytes(intern.lor_data),
            media_type=mime,
            headers={"Content-Disposition": f'inline; filename="{filename}"'},
        )

    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="LOR PDF binary not generated yet. Please view and save the LOR.",
    )


@router.get("/{intern_id}/image")
def get_lor_image(
    intern_id: int,
    db: Session = Depends(get_db),
):
    """
    Download or serve frozen LOR image PNG.
    """
    lor_rec = db.query(LOR).filter(LOR.intern_id == intern_id).first()
    if lor_rec and lor_rec.image_data:
        ref_no = lor_rec.reference_number or f"PRO_INT_LOR_{intern_id:03d}"
        ref_safe = ref_no.replace("/", "_").replace("\\", "_")
        return Response(
            content=bytes(lor_rec.image_data),
            media_type="image/png",
            headers={"Content-Disposition": f'inline; filename="{ref_safe}.png"'},
        )

    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="Frozen LOR image not found.",
    )


@router.delete("/{intern_id}")
def delete_lor(
    intern_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    exists = db.query(Intern.id).filter(Intern.id == intern_id).scalar()
    if not exists:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Intern record not found",
        )

    # Bulk UPDATE + bulk DELETE — no full row reads
    db.execute(
        update(Intern)
        .where(Intern.id == intern_id)
        .values(lor=None, lor_data=None, lor_mime=None)
    )
    db.query(LOR).filter(LOR.intern_id == intern_id).delete(synchronize_session=False)
    db.commit()

    return {"message": "Letter of recommendation deleted successfully"}
