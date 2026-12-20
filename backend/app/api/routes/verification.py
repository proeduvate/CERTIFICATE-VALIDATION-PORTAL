import urllib.parse
from datetime import date
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import or_, update
from sqlalchemy.orm import Session, load_only, joinedload

from app.core.config import settings
from app.core.security import require_admin
from app.db.session import get_db
from app.models.certificate import Certificate
from app.models.intern import Intern
from app.models.lor import LOR
from app.models.user import User
from app.schemas.verification import (
    VerificationResult,
    VerifyInternRequest,
)

router = APIRouter(tags=["Verification"])


def _document_url(path: str | None) -> str | None:
    if not path:
        return None
    if path.startswith(("http://", "https://", "/")):
        return path
    return f"/{path.lstrip('/')}"


def _intern_doc_url(intern: Intern, kind: str) -> str | None:
    if getattr(intern, f"{kind}_data", None) is not None or getattr(intern, kind, None):
        val = getattr(intern, kind, None)
        if val and val.startswith("/"):
            return val
        return f"/api/v1/interns/{intern.id}/documents/{kind}/download"
    return None


# ---------------------------------------------------------------------------
# Public lookup, keyed on the intern ID printed on the certificate.
# ---------------------------------------------------------------------------


@router.get(
    "/verify/{intern_id:path}",
    response_model=VerificationResult,
    summary="Verify an intern's credentials by intern ID or certificate number (no auth)",
)
def verify_by_intern_id(intern_id: str, db: Session = Depends(get_db)):
    """
    Everything a third party legitimately needs to check a placement:
    who the intern is, what the internship was, the certificate issued for it,
    and the supporting documents.
    """
    raw_ref = intern_id.strip()
    unquoted = urllib.parse.unquote(raw_ref).strip()
    normalized = unquoted.replace("%2F", "/").replace("%2f", "/")

    # Defer all blob columns — verification only needs scalar fields
    _intern_meta = [
        load_only(
            Intern.id, Intern.intern_id, Intern.name, Intern.department,
            Intern.college, Intern.year, Intern.location, Intern.internship_role,
            Intern.domain, Intern.mode, Intern.organization, Intern.mentor,
            Intern.start_date, Intern.end_date, Intern.duration, Intern.status,
            Intern.is_extended, Intern.original_end_date, Intern.extension_reason,
            Intern.extension_duration, Intern.verification_status, Intern.verified_by,
            Intern.verification_date, Intern.certificate, Intern.lor,
            Intern.offer_letter, Intern.acknowledgement_letter,
            Intern.terms_conditions,
        )
    ]

    # 1. Search Intern table by intern_id (raw, unquoted, normalized)
    intern = (
        db.query(Intern)
        .options(*_intern_meta)
        .filter(
            or_(
                Intern.intern_id.ilike(raw_ref),
                Intern.intern_id.ilike(unquoted),
                Intern.intern_id.ilike(normalized),
            )
        )
        .first()
    )

    # 2. Search Certificate table by certificate_number — join intern in same query
    if not intern:
        cert = (
            db.query(Certificate)
            .options(joinedload(Certificate.intern).options(*_intern_meta))
            .filter(
                or_(
                    Certificate.certificate_number.ilike(raw_ref),
                    Certificate.certificate_number.ilike(unquoted),
                    Certificate.certificate_number.ilike(normalized),
                )
            )
            .first()
        )
        if cert and cert.intern:
            intern = cert.intern

    # 3. Search Intern by numeric ID if reference is digits
    if not intern and (raw_ref.isdigit() or unquoted.isdigit()):
        num_id = int(raw_ref) if raw_ref.isdigit() else int(unquoted)
        intern = (
            db.query(Intern)
            .options(*_intern_meta)
            .filter(Intern.id == num_id)
            .first()
        )

    if not intern:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No intern record matches that ID",
        )

    verification_status = intern.verification_status or "Pending"

    # Nothing is published until an administrator has signed the record off.
    if verification_status.lower() != "verified":
        return {
            "verified": False,
            "intern_id": intern.intern_id or unquoted,
            "status": verification_status,
        }

    # One certificate per intern; take the most recent if several exist.
    certificate = (
        db.query(Certificate)
        .filter(Certificate.intern_id == intern.id)
        .order_by(Certificate.id.desc())
        .first()
    )

    documents = [
        {"key": "OL", "label": "Offer letter", "url": _intern_doc_url(intern, "offer_letter")},
        {
            "key": "AL",
            "label": "Acknowledgement letter",
            "url": _intern_doc_url(intern, "acknowledgement_letter"),
        },
        {
            "key": "TC",
            "label": "Terms and conditions",
            "url": _intern_doc_url(intern, "terms_conditions"),
        },
        {
            "key": "LOR",
            "label": "Letter of recommendation",
            "url": _intern_doc_url(intern, "lor"),
        },
    ]

    return {
        "verified": True,
        "intern_id": intern.intern_id or unquoted,
        "status": verification_status,
        "intern": {
            "name": intern.name,
            "intern_id": intern.intern_id,
            "department": intern.department,
            "college": intern.college,
            "year": intern.year,
            "location": intern.location,
        },
        "internship": {
            "internship_role": intern.internship_role,
            "domain": intern.domain,
            "mode": intern.mode,
            "organization": intern.organization,
            "mentor": intern.mentor,
            "start_date": intern.start_date,
            "end_date": intern.end_date,
            "duration": intern.duration,
            "status": intern.status,
            "is_extended": intern.is_extended,
            "original_end_date": intern.original_end_date,
            "extension_reason": intern.extension_reason,
            "extension_duration": intern.extension_duration,
        },
        "certificate": (
            {
                "certificate_number": certificate.certificate_number,
                "issue_date": certificate.issue_date,
                "url": _document_url(certificate.file_path),
                "is_frozen": bool(certificate.is_frozen or (certificate.image_data is not None)),
            }
            if certificate
            else None
        ),
        "documents": documents,
        "verification": {
            "status": verification_status,
            "verified_by": intern.verified_by,
            "verification_date": intern.verification_date,
        },
    }


# ---------------------------------------------------------------------------
# Admin sign-off
# ---------------------------------------------------------------------------


@router.post("/interns/{intern_id}/verify", tags=["Intern"])
def verify_intern(
    intern_id: int,
    payload: VerifyInternRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """
    Mark a record verified.
    """
    intern = (
        db.query(Intern)
        .options(load_only(
            Intern.id, Intern.intern_id, Intern.email, Intern.certificate,
            Intern.verification_status, Intern.submission_status,
            Intern.intern_photo, Intern.internship_document,
            Intern.intern_photo_data, Intern.internship_document_data,
        ))
        .filter(Intern.id == intern_id)
        .first()
    )

    if not intern:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Intern not found",
        )

    if payload.code != settings.VERIFICATION_CODE:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="That verification code is not valid",
        )

    has_photo = bool(intern.intern_photo_data or intern.intern_photo)
    has_doc = bool(intern.internship_document_data or intern.internship_document)
    is_submitted = (intern.submission_status == "Submitted") or (has_photo and has_doc)

    if not is_submitted:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot verify record until required documents (Intern Photo and Internship Document) are submitted by the intern.",
        )

    # Verification sign-off requires all issued credentials to be frozen
    if payload.verification_status and payload.verification_status.strip().lower() == "verified":
        certs = db.query(Certificate).filter(Certificate.intern_id == intern.id).all()
        if not certs and not intern.certificate:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot verify record: An internship certificate has not been issued for this intern yet. Please issue and freeze the certificate first.",
            )

        unfrozen_certs = [c for c in certs if not c.is_frozen]
        if unfrozen_certs:
            cert_refs = ", ".join(c.certificate_number for c in unfrozen_certs)
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cannot verify record without freezing the issued certificate ({cert_refs}). Please freeze the certificate first.",
            )

        lors = db.query(LOR).filter(LOR.intern_id == intern.id).all()
        unfrozen_lors = [l for l in lors if not l.is_frozen]
        if unfrozen_lors:
            lor_refs = ", ".join(l.reference_number or f"LOR #{l.id}" for l in unfrozen_lors)
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cannot verify record without freezing the issued Letter of Recommendation ({lor_refs}). Please freeze the LOR first.",
            )

    verification_date = payload.verification_date or date.today()
    values: dict = {
        "verification_status": payload.verification_status,
        "verified_by": payload.verified_by.strip(),
        "verification_date": verification_date,
    }
    if payload.remarks is not None:
        values["remarks"] = payload.remarks

    db.execute(update(Intern).where(Intern.id == intern_id).values(**values))
    db.commit()

    try:
        from app.core.cache import version_manager, cache_manager
        version_manager.bump_version("interns:list")
        version_manager.bump_version("verification")
        version_manager.bump_version("dashboard")
        cache_manager._purge_files("interns", prefix="list_")
        cache_manager._purge_files("verification")
        cache_manager._purge_files("dashboard")
        version_manager.bump_entity("intern", intern.id, additional_keys=[intern.intern_id, intern.email])
        cache_manager._purge_files("interns", contains=f"_{intern.id}.")
    except Exception:
        pass

    return {
        "message": f"Record marked {payload.verification_status.lower()}",
        "verification_status": payload.verification_status,
        "verified_by": payload.verified_by.strip(),
        "verification_date": verification_date,
    }

