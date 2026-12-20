import os
import tempfile
import uuid
from datetime import date

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    UploadFile,
    Response,
    status,
)
from fastapi.responses import FileResponse
from openpyxl import Workbook
from sqlalchemy import func, update
from sqlalchemy.orm import Session, selectinload, defer, load_only

from app.core.security import get_current_user, require_admin
from app.db.session import get_db
from app.models.certificate import Certificate
from app.models.document import Document
from app.models.intern import Intern
from app.models.lor import LOR
from app.models.user import User
from app.schemas.intern import (
    InternCreate,
    InternResponse,
    InternUpdate,
    InternExtendRequest,
)
from app.utils.uploads import delete_upload, save_upload

# The document slots an admin can upload against an intern. The first four are
# what public verification exposes.
DOCUMENT_KINDS = {
    "offer_letter": "Offer letter",
    "acknowledgement_letter": "Acknowledgement letter",
    "terms_conditions": "Terms and conditions",
    "lor": "Letter of recommendation",
    "completion_letter": "Completion letter",
    "resume": "Resume",
    "intern_photo": "Intern photo",
    "internship_document": "Internship document",
}

router = APIRouter(prefix="/interns", tags=["Intern"])


# Columns that are never needed for metadata operations — defer them so they
# are not transferred on every row fetch.
_BLOB_COLS = [
    defer(Intern.offer_letter_data),
    defer(Intern.acknowledgement_letter_data),
    defer(Intern.terms_conditions_data),
    defer(Intern.lor_data),
    defer(Intern.completion_letter_data),
    defer(Intern.certificate_data),
    defer(Intern.resume_data),
    defer(Intern.intern_photo_data),
    defer(Intern.internship_document_data),
]


def _get_or_404(db: Session, intern_id: int) -> Intern:
    intern = db.query(Intern).filter(Intern.id == intern_id).first()

    if not intern:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Intern not found",
        )

    return intern


def _get_or_404_no_blobs(db: Session, intern_id: int) -> Intern:
    """Fetch intern without binary columns — use for metadata-only operations."""
    intern = (
        db.query(Intern)
        .options(*_BLOB_COLS)
        .filter(Intern.id == intern_id)
        .first()
    )

    if not intern:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Intern not found",
        )

    return intern


def _recalculate_attendance(intern: Intern) -> None:
    """Keep the stored percentage consistent with the day counts."""
    working = intern.working_days or 0
    present = intern.present_days or 0

    intern.attendance_percentage = (
        round(present / working * 100, 1) if working > 0 else 0
    )


# ---------------------------------------------------------------------------
# Collection
#
# Literal paths (/search, /export, /pagination) must stay above /{id} or
# FastAPI matches them as an id and returns 422.
# ---------------------------------------------------------------------------


@router.get("/")
def get_all_interns(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    from sqlalchemy import exists, literal_column

    # Only the columns the listing table actually renders.
    _LIST_COLS = load_only(
        Intern.id,
        Intern.name,
        Intern.email,
        Intern.intern_id,
        Intern.department,
        Intern.college,
        Intern.internship_role,
        Intern.mentor,
        Intern.mode,
        Intern.status,
        Intern.start_date,
        Intern.end_date,
        Intern.is_extended,
        Intern.original_end_date,
        Intern.extension_reason,
        Intern.lor,
        Intern.intern_photo,
        Intern.internship_document,
        Intern.submission_status,
        Intern.verification_status,
        Intern.lor_skipped,
    )

    rows = (
        db.query(Intern)
        .options(_LIST_COLS)
        .order_by(Intern.id.desc())
        .all()
    )

    if not rows:
        return []

    intern_ids = [r.id for r in rows]

    cert_ids = set(
        r[0] for r in db.query(Certificate.intern_id)
        .filter(Certificate.intern_id.in_(intern_ids))
        .all()
    )
    lor_ids = set(
        r[0] for r in db.query(LOR.intern_id)
        .filter(LOR.intern_id.in_(intern_ids))
        .all()
    )

    return [
        {
            "id": r.id,
            "name": r.name,
            "email": r.email,
            "intern_id": r.intern_id,
            "department": r.department,
            "college": r.college,
            "internship_role": r.internship_role,
            "mentor": r.mentor,
            "mode": r.mode,
            "status": r.status,
            "start_date": r.start_date,
            "end_date": r.end_date,
            "is_extended": r.is_extended,
            "original_end_date": r.original_end_date,
            "extension_reason": r.extension_reason,
            "lor": r.lor,
            "intern_photo": r.intern_photo,
            "internship_document": r.internship_document,
            "submission_status": r.submission_status,
            "verification_status": r.verification_status,
            "lor_skipped": r.lor_skipped,
            "has_certificate": r.id in cert_ids,
            "has_lor": (r.id in lor_ids) or bool(r.lor),
        }
        for r in rows
    ]


@router.post(
    "/",
    response_model=InternResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_intern(
    intern: InternCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    if db.query(Intern).filter(Intern.email == intern.email).first():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="An intern with this email already exists",
        )

    if intern.intern_id and (
        db.query(Intern).filter(Intern.intern_id == intern.intern_id).first()
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="An intern with this intern ID already exists",
        )

    new_intern = Intern(**intern.model_dump())
    _recalculate_attendance(new_intern)

    db.add(new_intern)
    db.commit()
    db.refresh(new_intern)

    return new_intern


@router.get("/search", response_model=list[InternResponse])
def search_intern(
    name: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return (
        db.query(Intern)
        .options(*_BLOB_COLS)
        .filter(Intern.name.ilike(f"%{name}%"))
        .order_by(Intern.id.desc())
        .all()
    )


@router.get("/search/email", response_model=InternResponse)
def search_by_email(
    email: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    intern = (
        db.query(Intern)
        .options(*_BLOB_COLS)
        .filter(Intern.email == email)
        .first()
    )

    if not intern:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Intern not found",
        )

    return intern


@router.get("/department/{department}", response_model=list[InternResponse])
def get_department(
    department: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return db.query(Intern).options(*_BLOB_COLS).filter(Intern.department == department).all()


@router.get("/status/{status_value}", response_model=list[InternResponse])
def get_status(
    status_value: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return db.query(Intern).options(*_BLOB_COLS).filter(Intern.status == status_value).all()


@router.get("/mentor/{mentor}", response_model=list[InternResponse])
def get_mentor(
    mentor: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return db.query(Intern).options(*_BLOB_COLS).filter(Intern.mentor == mentor).all()


@router.get("/options")
def get_intern_options(
    q: str = Query("", max_length=100),
    limit: int = Query(20, ge=1, le=100),
    include_completed: bool = Query(True),
    eligible_for_certificate: bool = Query(False),
    only_completed: bool = Query(False),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Type-ahead source for the intern pickers.

    The pickers used to load every intern and filter in the browser, which
    stops being usable well before a thousand records. This searches in the
    database and returns only the columns a picker needs.
    """
    query = db.query(Intern)

    if eligible_for_certificate:
        # 1. Must be Completed
        query = query.filter(func.lower(Intern.status) == "completed")

        # 2. Must have submitted document collection form
        query = query.filter(
            (Intern.submission_status == "Submitted")
            | (Intern.intern_photo_data.isnot(None) & Intern.internship_document_data.isnot(None))
            | (Intern.intern_photo.isnot(None) & Intern.internship_document.isnot(None))
        )

        # 3. Must not already have a certificate issued
        cert_subq = db.query(Certificate.intern_id).subquery()
        query = query.filter(Intern.id.not_in(cert_subq))
    elif only_completed:
        # Must have completed the internship
        query = query.filter(func.lower(Intern.status) == "completed")
    elif not include_completed:
        query = query.filter(
            (Intern.status.is_(None)) | (func.lower(Intern.status) != "completed")
        )

    term = q.strip()
    if term:
        pattern = f"%{term}%"
        query = query.filter(
            Intern.name.ilike(pattern)
            | Intern.intern_id.ilike(pattern)
            | Intern.email.ilike(pattern)
            | Intern.department.ilike(pattern),
        )

    # Use a window COUNT to get total + rows in one round-trip
    from sqlalchemy import func as _func
    total_col = _func.count(Intern.id).over().label("_total")
    result_rows = (
        query
        .add_columns(total_col)
        .order_by(Intern.name.asc())
        .limit(limit)
        .all()
    )
    rows = [r[0] for r in result_rows]
    total = result_rows[0][1] if result_rows else 0

    intern_ids = [intern.id for intern in rows]
    cert_intern_ids = set()
    lor_intern_ids = set()
    if intern_ids:
        cert_intern_ids = set(
            c[0]
            for c in db.query(Certificate.intern_id)
            .filter(Certificate.intern_id.in_(intern_ids))
            .all()
        )
        lor_intern_ids = set(
            l[0]
            for l in db.query(LOR.intern_id)
            .filter(LOR.intern_id.in_(intern_ids))
            .all()
        )

    return {
        "total": total,
        "returned": len(rows),
        "results": [
            {
                "id": intern.id,
                "name": intern.name,
                "intern_id": intern.intern_id,
                "department": intern.department,
                "status": intern.status,
                "is_extended": intern.is_extended,
                "has_certificate": intern.id in cert_intern_ids,
                "has_lor": (intern.id in lor_intern_ids) or bool(intern.lor),
            }
            for intern in rows
        ],
    }


@router.get("/pagination")
def get_interns_paginated(
    page: int = Query(1, ge=1),
    size: int = Query(10, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    from sqlalchemy import func as _func

    # Single query: window COUNT avoids a second round-trip
    total_col = _func.count(Intern.id).over().label("_total")
    base_q = (
        db.query(Intern, total_col)
        .options(*_BLOB_COLS)
        .order_by(Intern.id.desc())
        .offset((page - 1) * size)
        .limit(size)
    )
    rows = base_q.all()
    total = rows[0][1] if rows else 0
    interns = [r[0] for r in rows]

    return {
        "page": page,
        "size": size,
        "total_records": total,
        "total_pages": (total + size - 1) // size,
        "data": [InternResponse.model_validate(i) for i in interns],
    }


@router.get("/export")
def export_interns(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    interns = db.query(Intern).options(*_BLOB_COLS).order_by(Intern.id).all()

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Interns"

    headers = [
        "ID", "Intern ID", "Name", "Email", "College", "Department",
        "Role", "Mentor", "Mode", "Status", "Start date", "End date",
        "Working days", "Present days", "Attendance %", "Verification",
        "Extended?", "Original End Date", "Extension Duration", "Extension Reason",
    ]
    sheet.append(headers)

    for intern in interns:
        sheet.append([
            intern.id,
            intern.intern_id,
            intern.name,
            intern.email,
            intern.college,
            intern.department,
            intern.internship_role,
            intern.mentor,
            intern.mode,
            intern.status,
            intern.start_date,
            intern.end_date,
            intern.working_days,
            intern.present_days,
            intern.attendance_percentage,
            intern.verification_status,
            "Yes" if intern.is_extended else "No",
            intern.original_end_date,
            intern.extension_duration,
            intern.extension_reason,
        ])

    for column in range(1, len(headers) + 1):
        sheet.column_dimensions[
            sheet.cell(row=1, column=column).column_letter
        ].width = 20

    # Was written to the process working directory, so concurrent exports
    # clobbered each other and the file was never cleaned up.
    handle = tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False)
    handle.close()
    workbook.save(handle.name)

    return FileResponse(
        handle.name,
        media_type=(
            "application/vnd.openxmlformats-officedocument"
            ".spreadsheetml.sheet"
        ),
        filename="interns.xlsx",
        background=None,
    )


def _find_intern_by_ref(db: Session, ref: str) -> Intern:
    from urllib.parse import unquote

    raw_ref = (ref or "").strip().strip("/")
    clean_ref = unquote(raw_ref).strip().strip("/")
    if not clean_ref:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Intern record reference is missing",
        )

    clean_ref_lower = clean_ref.lower()
    clean_ref_nodash = clean_ref_lower.replace("-", "").replace("_", "").replace(" ", "").replace("/", "")

    # 1. Match intern_id (case-insensitive)
    intern = db.query(Intern).filter(func.lower(Intern.intern_id) == clean_ref_lower).first()
    if intern:
        return intern

    # 2. Match intern_id ignoring hyphens/slashes/spaces (e.g. PRO/INT/MAR26/PD/004 vs PROINTMAR26PD004)
    if clean_ref_nodash:
        intern = (
            db.query(Intern)
            .filter(
                func.replace(
                    func.replace(
                        func.replace(
                            func.replace(func.lower(Intern.intern_id), "-", ""),
                            "_",
                            "",
                        ),
                        "/",
                        "",
                    ),
                    " ",
                    "",
                )
                == clean_ref_nodash
            )
            .first()
        )
        if intern:
            return intern

    # 3. Match email (case-insensitive)
    intern = db.query(Intern).filter(func.lower(Intern.email) == clean_ref_lower).first()
    if intern:
        return intern

    # 4. Match numeric primary key ID
    if clean_ref.isdigit():
        intern = db.query(Intern).filter(Intern.id == int(clean_ref)).first()
        if intern:
            return intern

    # 5. Match User table email or ID -> find Intern by email
    user = db.query(User).filter(func.lower(User.email) == clean_ref_lower).first()
    if not user and clean_ref.isdigit():
        user = db.query(User).filter(User.id == int(clean_ref)).first()

    if user and user.email:
        intern = db.query(Intern).filter(func.lower(Intern.email) == user.email.lower()).first()
        if intern:
            return intern

    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=f"Intern record not found for reference '{clean_ref}'. Please verify the Intern ID or Email address.",
    )


@router.get("/public-submission/{ref:path}")
def get_public_submission_info(ref: str, db: Session = Depends(get_db)):
    """
    Public lookup for document collection form (no auth required).
    Lookup by intern ID (including IDs with slashes), email, database ID, or user account email.
    """
    intern = _find_intern_by_ref(db, ref)

    if (intern.status or "").lower() == "terminated":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Document collection is disabled for terminated interns.",
        )

    has_photo = bool(intern.intern_photo_data or intern.intern_photo)
    has_doc = bool(intern.internship_document_data or intern.internship_document)
    is_submitted = (intern.submission_status == "Submitted") or (has_photo and has_doc)

    return {
        "id": intern.id,
        "intern_id": intern.intern_id,
        "name": intern.name,
        "email": intern.email,
        "department": intern.department,
        "college": intern.college,
        "organization": intern.organization,
        "internship_role": intern.internship_role,
        "submission_status": intern.submission_status or ("Submitted" if is_submitted else "Pending to receive"),
        "already_submitted": is_submitted,
    }


@router.post("/public-submission/{ref:path}")
def submit_public_documents(
    ref: str,
    photo: UploadFile = File(...),
    document: UploadFile = File(...),
    mentor_feedback: str | None = Form(None),
    training_feedback: str | None = Form(None),
    experience_feedback: str | None = Form(None),
    rating: int | None = Form(None),
    db: Session = Depends(get_db),
):
    """
    Public document collection endpoint (no auth required).
    Collects intern photo, internship document, and feedback.
    """
    intern = _find_intern_by_ref(db, ref)

    if (intern.status or "").lower() == "terminated":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Document collection is disabled for terminated interns.",
        )

    # Save photo
    photo_bytes, photo_mime, photo_name = save_upload(
        photo,
        folder="intern_photos",
        stem=f"photo_{intern.id}",
    )
    intern.intern_photo_data = photo_bytes
    intern.intern_photo_mime = photo_mime
    intern.intern_photo = f"/api/v1/interns/{intern.id}/documents/intern_photo/download"

    # Save internship document
    doc_bytes, doc_mime, doc_name = save_upload(
        document,
        folder="internship_docs",
        stem=f"doc_{intern.id}",
    )
    intern.internship_document_data = doc_bytes
    intern.internship_document_mime = doc_mime
    intern.internship_document = f"/api/v1/interns/{intern.id}/documents/internship_document/download"

    # Save feedback & rating
    if mentor_feedback is not None:
        intern.mentor_feedback = mentor_feedback.strip()
    if training_feedback is not None:
        intern.training_feedback = training_feedback.strip()
    if experience_feedback is not None:
        intern.experience_feedback = experience_feedback.strip()
    if rating is not None:
        intern.rating = rating

    intern.submission_status = "Submitted"
    if not intern.verification_status or intern.verification_status.lower() in ("pending to receive", "pending"):
        intern.verification_status = "Pending Verification"

    db.commit()
    db.refresh(intern)

    try:
        from app.core.cache import version_manager
        version_manager.bump_entity("intern", intern.id, additional_keys=[intern.intern_id, intern.email])
    except Exception:
        pass

    return {
        "message": "Documents and feedback submitted successfully!",
        "submission_status": intern.submission_status,
    }


@router.delete("/{intern_id}/submission")
def delete_intern_submission(
    intern_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    # Load only the columns needed to decide the new verification_status value.
    intern = (
        db.query(Intern)
        .options(
            load_only(
                Intern.id, Intern.intern_id, Intern.email,
                Intern.verification_status, Intern.submission_status,
            )
        )
        .filter(Intern.id == intern_id)
        .first()
    )
    if not intern:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Intern not found")

    new_verification = (
        intern.verification_status
        if (intern.verification_status or "").lower() == "verified"
        else "Pending to receive"
    )

    # Single bulk UPDATE — no blob columns read or written via ORM
    db.execute(
        update(Intern)
        .where(Intern.id == intern_id)
        .values(
            intern_photo=None,
            intern_photo_data=None,
            intern_photo_mime=None,
            internship_document=None,
            internship_document_data=None,
            internship_document_mime=None,
            mentor_feedback=None,
            training_feedback=None,
            experience_feedback=None,
            rating=None,
            submission_status="Pending to receive",
            verification_status=new_verification,
        )
    )
    db.commit()

    try:
        from app.core.cache import version_manager
        version_manager.bump_entity("intern", intern.id, additional_keys=[intern.intern_id, intern.email])
    except Exception:
        pass

    return {
        "message": "Submission deleted successfully. You can now resend the submission link to the intern.",
        "submission_status": "Pending to receive",
    }


@router.post("/{intern_id}/skip-lor")
def skip_lor_for_intern(
    intern_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    intern = (
        db.query(Intern)
        .options(load_only(Intern.id, Intern.name, Intern.intern_id, Intern.email))
        .filter(Intern.id == intern_id)
        .first()
    )
    if not intern:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Intern not found")

    db.execute(update(Intern).where(Intern.id == intern_id).values(lor_skipped=True))
    db.commit()

    try:
        from app.core.cache import version_manager, cache_manager
        version_manager.bump_entity("intern", intern.id, additional_keys=[intern.intern_id, intern.email])
        version_manager.bump_version("interns:list")
        version_manager.bump_version("dashboard")
        cache_manager._purge_files("interns", prefix="list_")
        cache_manager._purge_files("interns", contains=f"_{intern.id}.")
        cache_manager._purge_files("dashboard")
    except Exception:
        pass

    return {
        "message": f"LOR skipped for {intern.name}. Intern moved to verification queue.",
        "lor_skipped": True,
    }


@router.post("/{intern_id}/unskip-lor")
def unskip_lor_for_intern(
    intern_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    intern = (
        db.query(Intern)
        .options(load_only(Intern.id, Intern.name, Intern.intern_id, Intern.email))
        .filter(Intern.id == intern_id)
        .first()
    )
    if not intern:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Intern not found")

    db.execute(update(Intern).where(Intern.id == intern_id).values(lor_skipped=False))
    db.commit()

    try:
        from app.core.cache import version_manager, cache_manager
        version_manager.bump_entity("intern", intern.id, additional_keys=[intern.intern_id, intern.email])
        version_manager.bump_version("interns:list")
        version_manager.bump_version("dashboard")
        cache_manager._purge_files("interns", prefix="list_")
        cache_manager._purge_files("interns", contains=f"_{intern.id}.")
        cache_manager._purge_files("dashboard")
    except Exception:
        pass

    return {
        "message": f"LOR requirement restored for {intern.name}.",
        "lor_skipped": False,
    }


# ---------------------------------------------------------------------------
# Single record
# ---------------------------------------------------------------------------



@router.get("/{intern_id}")
def get_intern_by_id(
    intern_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Grouped view backing the intern detail tabs."""
    intern = (
        db.query(Intern)
        .options(
            *_BLOB_COLS,
            selectinload(Intern.certificates).load_only(
                Certificate.id, Certificate.certificate_number, Certificate.is_frozen
            ),
            selectinload(Intern.lors).load_only(
                LOR.id, LOR.reference_number, LOR.is_frozen
            ),
        )
        .filter(Intern.id == intern_id)
        .first()
    )
    if not intern:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Intern not found",
        )

    return {
        # The response omitted the primary key, so the client had no id to
        # link back to for edits or deletes.
        "id": intern.id,
        "has_certificate": intern.has_certificate,
        "certificate_number": intern.certificate_number,
        "is_certificate_frozen": intern.is_certificate_frozen,
        "has_lor": intern.has_lor,
        "lor_reference": intern.lor_reference,
        "is_lor_frozen": intern.is_lor_frozen,
        "identity_details": {
            "name": intern.name,
            "email": intern.email,
            "intern_id": intern.intern_id,
            "department": intern.department,
            "college": intern.college,
            "dob": intern.dob,
            "linkedin": intern.linkedin,
            "github": intern.github,
            "year": intern.year,
            "location": intern.location,
            "referral_person": intern.referral_person,
        },
        "internship_information": {
            "organization": intern.organization,
            "mentor": intern.mentor,
            "domain": intern.domain,
            "mode": intern.mode,
            "status": intern.status,
            "internship_role": intern.internship_role,
            "duration": intern.duration,
            "start_date": intern.start_date,
            "end_date": intern.end_date,
            "is_extended": intern.is_extended,
            "original_end_date": intern.original_end_date,
            "extension_reason": intern.extension_reason,
            "extension_date": intern.extension_date,
            "extension_duration": intern.extension_duration,
        },
        "work_task_summary": {
            "work_year": intern.work_year,
            "work_domain": intern.work_domain,
            "responsibilities": intern.responsibilities,
            "work_information": intern.work_information,
        },
        "attendance_summary": {
            "present_days": intern.present_days,
            "absent_days": intern.absent_days,
            "leave_days": intern.leave_days,
            "working_days": intern.working_days,
            "holidays": intern.holidays,
            "attendance_percentage": intern.attendance_percentage,
        },
        "documents": {
            "offer_letter": intern.offer_letter,
            "acknowledgement_letter": intern.acknowledgement_letter,
            "terms_conditions": intern.terms_conditions,
            "lor": intern.lor,
            "completion_letter": intern.completion_letter,
            "resume": intern.resume,
        },
        "document_submission": {
            "submission_status": (
                intern.submission_status
                or (
                    "Submitted"
                    if (intern.intern_photo or intern.intern_photo_data)
                    and (intern.internship_document or intern.internship_document_data)
                    else "Pending to receive"
                )
            ),
            "intern_photo": (
                f"/api/v1/interns/{intern.id}/documents/intern_photo/download"
                if intern.intern_photo or intern.intern_photo_data
                else None
            ),
            "internship_document": (
                f"/api/v1/interns/{intern.id}/documents/internship_document/download"
                if intern.internship_document or intern.internship_document_data
                else None
            ),
            "mentor_feedback": intern.mentor_feedback,
            "training_feedback": intern.training_feedback,
            "experience_feedback": intern.experience_feedback,
            "rating": intern.rating,
        },
        "verification": {
            "verification_status": (
                intern.verification_status
                or (
                    "Pending Verification"
                    if (intern.submission_status == "Submitted")
                    or (
                        (intern.intern_photo or intern.intern_photo_data)
                        and (intern.internship_document or intern.internship_document_data)
                    )
                    else "Pending to receive"
                )
            ),
            "verified_by": intern.verified_by,
            "verification_date": intern.verification_date,
            "remarks": intern.remarks,
        },
    }


@router.put("/{intern_id}", response_model=InternResponse)
def update_intern(
    intern_id: int,
    intern_data: InternUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    intern = _get_or_404_no_blobs(db, intern_id)

    updates = intern_data.model_dump(exclude_unset=True)

    if "email" in updates:
        clash = (
            db.query(Intern)
            .filter(Intern.email == updates["email"], Intern.id != intern_id)
            .first()
        )
        if clash:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Another intern already uses this email",
            )

    for key, value in updates.items():
        setattr(intern, key, value)

    if {"present_days", "working_days"} & updates.keys():
        _recalculate_attendance(intern)

    db.commit()
    db.refresh(intern)

    return intern


@router.delete("/{intern_id}")
def delete_intern(
    intern_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    intern = _get_or_404_no_blobs(db, intern_id)

    try:
        # Delete related records explicitly to guarantee deletion regardless of DB foreign key configuration
        db.query(Certificate).filter(Certificate.intern_id == intern.id).delete(synchronize_session=False)
        db.query(Document).filter(Document.intern_id == intern.id).delete(synchronize_session=False)
        db.query(LOR).filter(LOR.intern_id == intern.id).delete(synchronize_session=False)

        db.delete(intern)
        db.commit()
    except Exception as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Failed to delete intern: {str(exc)}",
        )

    return {"message": "Intern deleted successfully"}


# ---------------------------------------------------------------------------
# Documents
#
# Paths used to be typed in by hand, which meant the admin had to put the file
# somewhere reachable first. These accept the file itself.
# ---------------------------------------------------------------------------


@router.post("/{intern_id}/documents/{kind}")
def upload_intern_document(
    intern_id: int,
    kind: str,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    if kind not in DOCUMENT_KINDS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Unknown document type. Expected one of: "
                f"{', '.join(sorted(DOCUMENT_KINDS))}"
            ),
        )

    intern = _get_or_404(db, intern_id)

    contents, content_type, name = save_upload(
        file,
        folder="documents",
        stem=f"{intern.intern_id or intern.id}-{kind}",
    )

    url_path = f"/api/v1/interns/{intern.id}/documents/{kind}/download?v={uuid.uuid4().hex[:8]}"

    setattr(intern, f"{kind}_data", contents)
    setattr(intern, f"{kind}_mime", content_type)
    setattr(intern, kind, url_path)
    db.commit()

    return {
        "message": f"{DOCUMENT_KINDS[kind]} uploaded",
        "kind": kind,
        "label": DOCUMENT_KINDS[kind],
        "url": url_path,
        "path": url_path,
    }


@router.get("/{intern_id}/documents/{kind}/download")
def download_intern_document(
    intern_id: int,
    kind: str,
    db: Session = Depends(get_db),
):
    if kind not in DOCUMENT_KINDS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unknown document type",
        )

    intern = _get_or_404(db, intern_id)
    file_data = getattr(intern, f"{kind}_data", None)
    mime_type = getattr(intern, f"{kind}_mime", None) or "application/pdf"

    if not file_data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No {DOCUMENT_KINDS[kind]} uploaded for this intern",
        )

    ext = "pdf"
    if mime_type:
        if "image/jpeg" in mime_type or "image/jpg" in mime_type:
            ext = "jpg"
        elif "image/png" in mime_type:
            ext = "png"
        elif "image/webp" in mime_type:
            ext = "webp"
        elif "application/pdf" in mime_type:
            ext = "pdf"

    filename = f"{intern.intern_id or intern.id}-{kind}.{ext}"
    return Response(
        content=bytes(file_data),
        media_type=mime_type,
        headers={"Content-Disposition": f'inline; filename="{filename}"'},
    )


@router.delete("/{intern_id}/documents/{kind}")
def delete_intern_document(
    intern_id: int,
    kind: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    if kind not in DOCUMENT_KINDS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unknown document type",
        )

    intern = _get_or_404(db, intern_id)

    setattr(intern, f"{kind}_data", None)
    setattr(intern, f"{kind}_mime", None)
    setattr(intern, kind, None)
    db.commit()

    return {"message": f"{DOCUMENT_KINDS[kind]} removed", "kind": kind}



# ---------------------------------------------------------------------------
# Lifecycle
# ---------------------------------------------------------------------------


@router.post("/{intern_id}/complete")
def complete_internship(
    intern_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """
    Mark an internship finished.

    Its own endpoint rather than a status edit so that completing someone is a
    deliberate act with one obvious meaning, and so the end date is stamped
    without the admin having to remember to set it.
    """
    intern = (
        db.query(Intern)
        .options(load_only(Intern.id, Intern.name, Intern.status, Intern.end_date))
        .filter(Intern.id == intern_id)
        .first()
    )
    if not intern:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Intern not found")

    if intern.status == "Completed":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This internship is already marked completed",
        )

    end_date = intern.end_date or date.today()
    db.execute(
        update(Intern)
        .where(Intern.id == intern_id)
        .values(status="Completed", end_date=end_date)
    )
    db.commit()

    return {
        "message": f"{intern.name}'s internship marked completed",
        "status": "Completed",
        "end_date": end_date,
    }


@router.post("/{intern_id}/reopen")
def reopen_internship(
    intern_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Undo a completion or termination — returning intern status to active."""
    intern = (
        db.query(Intern)
        .options(load_only(Intern.id, Intern.name))
        .filter(Intern.id == intern_id)
        .first()
    )
    if not intern:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Intern not found")

    db.execute(update(Intern).where(Intern.id == intern_id).values(status="Active"))
    db.commit()

    return {"message": f"{intern.name} moved back to active", "status": "Active"}


@router.post("/{intern_id}/terminate")
def terminate_internship(
    intern_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Mark an internship as terminated."""
    intern = (
        db.query(Intern)
        .options(load_only(Intern.id, Intern.name, Intern.status, Intern.end_date))
        .filter(Intern.id == intern_id)
        .first()
    )
    if not intern:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Intern not found")

    if intern.status == "Terminated":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This internship is already marked terminated",
        )

    end_date = intern.end_date or date.today()
    db.execute(
        update(Intern)
        .where(Intern.id == intern_id)
        .values(status="Terminated", end_date=end_date)
    )
    db.commit()

    return {
        "message": f"{intern.name}'s internship marked terminated",
        "status": "Terminated",
        "end_date": end_date,
    }


@router.post("/{intern_id}/extend")
def extend_internship(
    intern_id: int,
    payload: InternExtendRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """
    Extend the internship duration with a verified reason and new end date.
    Updates the end date so it reflects across all details and certificates.
    """
    intern = (
        db.query(Intern)
        .options(load_only(
            Intern.id, Intern.name, Intern.status,
            Intern.start_date, Intern.end_date, Intern.is_extended,
            Intern.original_end_date, Intern.duration,
        ))
        .filter(Intern.id == intern_id)
        .first()
    )
    if not intern:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Intern not found")

    if intern.start_date and payload.new_end_date < intern.start_date:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New end date cannot be earlier than start date",
        )

    if intern.end_date and payload.new_end_date <= intern.end_date:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New end date must be after current end date",
        )

    original_end_date = intern.original_end_date if (intern.is_extended and intern.original_end_date) else intern.end_date
    new_status = "Active" if intern.status in ("Completed", "Terminated") else intern.status
    extension_duration = payload.extension_duration.strip() if payload.extension_duration else intern.extension_duration
    new_duration = payload.updated_duration.strip() if payload.updated_duration else intern.duration
    today = date.today()

    # Bulk UPDATE intern — no ORM refresh needed
    db.execute(
        update(Intern)
        .where(Intern.id == intern_id)
        .values(
            is_extended=True,
            end_date=payload.new_end_date,
            original_end_date=original_end_date,
            extension_reason=payload.reason.strip(),
            extension_date=today,
            extension_duration=extension_duration,
            duration=new_duration,
            status=new_status,
        )
    )

    # Bulk UPDATE certificates — avoids lazy-loading each cert's blob columns
    db.execute(
        update(Certificate)
        .where(Certificate.intern_id == intern_id)
        .values(is_frozen=False, image_data=None, file_data=None)
    )

    db.commit()

    return {
        "message": f"Internship duration extended for {intern.name}",
        "id": intern.id,
        "is_extended": True,
        "start_date": intern.start_date,
        "end_date": payload.new_end_date,
        "original_end_date": original_end_date,
        "duration": new_duration,
        "extension_duration": extension_duration,
        "extension_reason": payload.reason.strip(),
        "extension_date": today,
        "status": new_status,
    }


@router.post("/{intern_id}/revert-extension")
def revert_extension(
    intern_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Revert an extension back to the intern's original end date."""
    intern = (
        db.query(Intern)
        .options(load_only(Intern.id, Intern.name, Intern.is_extended, Intern.original_end_date))
        .filter(Intern.id == intern_id)
        .first()
    )
    if not intern:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Intern not found")

    if not intern.is_extended:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This intern is not marked as extended",
        )

    reverted_end_date = intern.original_end_date

    db.execute(
        update(Intern)
        .where(Intern.id == intern_id)
        .values(
            is_extended=False,
            end_date=reverted_end_date,
            extension_reason=None,
            extension_duration=None,
            extension_date=None,
            original_end_date=None,
        )
    )

    db.execute(
        update(Certificate)
        .where(Certificate.intern_id == intern_id)
        .values(is_frozen=False, image_data=None, file_data=None)
    )

    db.commit()

    return {
        "message": f"Extension reverted for {intern.name}",
        "id": intern.id,
        "is_extended": False,
        "end_date": reverted_end_date,
    }

