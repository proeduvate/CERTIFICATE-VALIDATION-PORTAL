import base64
import io
import os
from pydantic import BaseModel
from reportlab.lib.pagesizes import A4, landscape
from reportlab.pdfgen import canvas
from reportlab.lib.utils import ImageReader

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import update
from sqlalchemy.orm import Session, joinedload, load_only

from app.core.config import settings
from app.core.security import get_current_user, require_admin
from app.core.cache import version_manager, cache_manager
from app.db.session import get_db
from app.models.certificate import Certificate
from app.models.intern import Intern
from app.models.user import User
from app.schemas.certificate import (
    CertificateCreate,
    CertificateListItem,
    CertificateResponse,
    CertificateUpdate,
    PublicCertificateResponse,
)
from app.utils.certificate_generator import generate_certificate_number
from app.utils.pdf_generator import generate_certificate_image, generate_certificate_pdf
from app.utils.uploads import delete_upload, save_upload

router = APIRouter(prefix="/certificates", tags=["Certificates"])

# Columns needed for metadata operations — no blobs
_CERT_META = [
    Certificate.id, Certificate.intern_id, Certificate.certificate_number,
    Certificate.certificate_type, Certificate.issue_date, Certificate.file_path,
    Certificate.file_mime_type, Certificate.file_name, Certificate.qr_code,
    Certificate.is_frozen,
]


def _get_or_404(db: Session, certificate_id: int) -> Certificate:
    """Fetch certificate without blob columns — for metadata operations."""
    certificate = (
        db.query(Certificate)
        .options(load_only(*_CERT_META))
        .filter(Certificate.id == certificate_id)
        .first()
    )
    if not certificate:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Certificate not found",
        )
    return certificate


def _get_or_404_with_blobs(db: Session, certificate_id: int) -> Certificate:
    """Full fetch including binary columns — only for download/serve endpoints."""
    certificate = db.query(Certificate).filter(Certificate.id == certificate_id).first()
    if not certificate:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Certificate not found",
        )
    return certificate


# ---------------------------------------------------------------------------
# Public verification
# ---------------------------------------------------------------------------


@router.get(
    "/verify/{certificate_number}",
    response_model=PublicCertificateResponse,
    summary="Verify a certificate by its printed reference (no auth)",
)
def verify_certificate(certificate_number: str, db: Session = Depends(get_db)):
    # joinedload intern in the same query — avoids a second SELECT via lazy load
    certificate = (
        db.query(Certificate)
        .options(
            load_only(*_CERT_META),
            joinedload(Certificate.intern).load_only(
                Intern.name, Intern.internship_role, Intern.organization,
                Intern.department, Intern.college, Intern.start_date, Intern.end_date,
                Intern.duration, Intern.is_extended, Intern.original_end_date,
                Intern.verification_status,
            ),
        )
        .filter(Certificate.certificate_number == certificate_number.strip())
        .first()
    )

    if not certificate:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No certificate matches that reference",
        )

    intern = certificate.intern
    verified = (
        intern is not None
        and (intern.verification_status or "").lower() == "verified"
    )

    if not verified:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No verified certificate matches that reference",
        )

    return PublicCertificateResponse(
        certificate_number=certificate.certificate_number,
        certificate_type=getattr(certificate, "certificate_type", "completion") or "completion",
        issue_date=certificate.issue_date,
        intern_name=intern.name,
        internship_role=intern.internship_role,
        organization=intern.organization,
        department=intern.department,
        college=intern.college,
        start_date=intern.start_date,
        end_date=intern.end_date,
        duration=intern.duration,
        file_path=certificate.file_path,
        is_frozen=certificate.is_frozen,
        is_extended=intern.is_extended if intern else False,
        original_end_date=intern.original_end_date if intern else None,
    )


# ---------------------------------------------------------------------------
# Authenticated management
# ---------------------------------------------------------------------------


@router.get("/", response_model=list[CertificateListItem])
def get_certificates(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    # joinedload avoids N+1: one JOIN query instead of one SELECT per certificate
    certificates = (
        db.query(Certificate)
        .options(
            load_only(*_CERT_META),
            joinedload(Certificate.intern).load_only(
                Intern.name, Intern.intern_id, Intern.verification_status,
                Intern.status, Intern.is_extended,
            ),
        )
        .order_by(Certificate.id.desc())
        .all()
    )

    return [
        CertificateListItem(
            id=c.id,
            intern_id=c.intern_id,
            certificate_number=c.certificate_number,
            certificate_type=getattr(c, "certificate_type", "completion") or "completion",
            issue_date=c.issue_date,
            file_path=c.file_path,
            qr_code=c.qr_code,
            is_frozen=c.is_frozen,
            intern_name=c.intern.name if c.intern else None,
            intern_code=c.intern.intern_id if c.intern else None,
            verification_status=c.intern.verification_status if c.intern else None,
            internship_status=c.intern.status if c.intern else None,
            is_extended=c.intern.is_extended if c.intern else False,
        )
        for c in certificates
    ]


@router.post(
    "/",
    response_model=CertificateResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_certificate(
    certificate: CertificateCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    existing = (
        db.query(Certificate)
        .filter(Certificate.intern_id == certificate.intern_id)
        .first()
    )
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A certificate has already been issued for this intern. Delete the existing certificate record before issuing a new one.",
        )

    data = certificate.model_dump()
    data.pop("certificate_number", None)

    cert_type = data.get("certificate_type", "completion") or "completion"
    new_certificate = Certificate(**data)

    # Retry on the (unlikely) chance the random reference already exists.
    for _ in range(5):
        candidate = generate_certificate_number(cert_type=cert_type)
        clash = (
            db.query(Certificate)
            .filter(Certificate.certificate_number == candidate)
            .first()
        )
        if not clash:
            new_certificate.certificate_number = candidate
            break
    else:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Could not allocate a certificate number, please retry",
        )

    db.add(new_certificate)

    # Bulk UPDATE instead of fetching the full intern row
    db.execute(
        update(Intern)
        .where(Intern.id == new_certificate.intern_id)
        .values(certificate=new_certificate.certificate_number)
    )

    db.commit()
    db.refresh(new_certificate)

    try:
        version_manager.bump_version("interns:list")
        version_manager.bump_version("certificates:list")
        version_manager.bump_version("dashboard")
        version_manager.bump_version("verification")
        cache_manager._purge_files("interns", prefix="list_")
        cache_manager._purge_files("certificates", prefix="list_")
        cache_manager._purge_files("dashboard")
        cache_manager._purge_files("verification")
        if new_certificate.intern_id:
            version_manager.bump_entity("intern", new_certificate.intern_id)
            cache_manager._purge_files("interns", contains=f"_{new_certificate.intern_id}.")
    except Exception:
        pass

    return new_certificate


@router.get("/number/{certificate_number}", response_model=CertificateResponse)
def get_certificate_by_number(
    certificate_number: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    certificate = (
        db.query(Certificate)
        .filter(Certificate.certificate_number == certificate_number)
        .first()
    )

    if not certificate:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Certificate not found",
        )

    return certificate


@router.get("/{certificate_id}", response_model=CertificateResponse)
def get_certificate_by_id(
    certificate_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return _get_or_404(db, certificate_id)


@router.put("/{certificate_id}", response_model=CertificateResponse)
def update_certificate(
    certificate_id: int,
    certificate_data: CertificateUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    certificate = _get_or_404(db, certificate_id)

    for key, value in certificate_data.model_dump(exclude_unset=True).items():
        setattr(certificate, key, value)

    db.commit()
    db.refresh(certificate)

    return certificate


@router.delete("/{certificate_id}")
def delete_certificate(
    certificate_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    certificate = _get_or_404(db, certificate_id)
    intern_id = certificate.intern_id

    # Bulk UPDATE instead of fetching the full intern row
    db.execute(
        update(Intern)
        .where(Intern.id == intern_id, Intern.certificate == certificate.certificate_number)
        .values(certificate=None)
    )

    db.delete(certificate)
    db.commit()

    try:
        version_manager.bump_version("interns:list")
        version_manager.bump_version("certificates:list")
        version_manager.bump_version("dashboard")
        version_manager.bump_version("verification")
        cache_manager._purge_files("interns", prefix="list_")
        cache_manager._purge_files("certificates", prefix="list_")
        cache_manager._purge_files("dashboard")
        cache_manager._purge_files("verification")
        if intern_id:
            version_manager.bump_entity("intern", intern_id)
            cache_manager._purge_files("interns", contains=f"_{intern_id}.")
    except Exception:
        pass

    return {"message": "Certificate deleted successfully"}


@router.post("/{certificate_id}/upload")
def upload_certificate(
    certificate_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    certificate = _get_or_404(db, certificate_id)

    contents, content_type, name = save_upload(
        file,
        folder="certificates",
        stem=certificate.certificate_number,
    )

    certificate.file_data = contents
    certificate.file_mime_type = content_type
    certificate.file_name = name
    certificate.file_path = f"/api/v1/certificates/{certificate.id}/download"
    db.commit()

    return {
        "message": "Certificate uploaded successfully",
        "file_path": certificate.file_path,
        "url": certificate.file_path,
    }


def _serve_certificate_pdf(certificate: Certificate, db: Session) -> Response:
    # Serve frozen DB stored PDF if frozen
    if certificate.is_frozen and certificate.file_data:
        filename = certificate.file_name or f"{certificate.certificate_number}.pdf"
        mime_type = certificate.file_mime_type or "application/pdf"
        return Response(
            content=bytes(certificate.file_data),
            media_type=mime_type,
            headers={"Content-Disposition": f'inline; filename="{filename}"'},
        )

    # Custom file attached
    if certificate.file_data and certificate.file_path and not certificate.file_path.endswith('/download'):
        filename = certificate.file_name or f"{certificate.certificate_number}.pdf"
        mime_type = certificate.file_mime_type or "application/pdf"
        return Response(
            content=bytes(certificate.file_data),
            media_type=mime_type,
            headers={"Content-Disposition": f'inline; filename="{filename}"'},
        )

    intern = certificate.intern

    s_date = intern.start_date.strftime("%B %d, %Y") if intern and intern.start_date else None
    e_date = intern.end_date.strftime("%B %d, %Y") if intern and intern.end_date else None
    i_date = (
        intern.verification_date.strftime("%d %B %Y").upper()
        if intern and intern.verification_date
        else (certificate.issue_date.strftime("%d %B %Y").upper() if certificate.issue_date else None)
    )

    pdf_bytes = generate_certificate_pdf(
        intern_name=intern.name if intern else "Certificate Holder",
        certificate_number=certificate.certificate_number,
        domain=intern.domain or intern.internship_role if intern else "FullStack Development",
        start_date=s_date,
        end_date=e_date,
        duration=intern.duration if intern else "3 MONTHS",
        mode=intern.mode if intern else "ONLINE",
        intern_id_code=intern.intern_id if intern else certificate.certificate_number,
        issue_date=i_date,
        verification_url=f"https://www.proeduvate.in/verify/{intern.intern_id if intern and intern.intern_id else certificate.certificate_number}",
    )

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{certificate.certificate_number}.pdf"'},
    )


def _serve_certificate_image(certificate: Certificate, db: Session):
    if certificate.is_frozen and certificate.image_data:
        return Response(
            content=bytes(certificate.image_data),
            media_type="image/png",
            headers={"Content-Disposition": f'inline; filename="{certificate.certificate_number}.png"'},
        )

    intern = certificate.intern
    s_date = intern.start_date.strftime("%B %d, %Y") if intern and intern.start_date else None
    e_date = intern.end_date.strftime("%B %d, %Y") if intern and intern.end_date else None
    i_date = (
        intern.verification_date.strftime("%d %B %Y").upper()
        if intern and intern.verification_date
        else (certificate.issue_date.strftime("%d %B %Y").upper() if certificate.issue_date else None)
    )

    img_bytes = generate_certificate_image(
        intern_name=intern.name if intern else "Certificate Holder",
        certificate_number=certificate.certificate_number,
        domain=intern.domain or intern.internship_role if intern else "FullStack Development",
        start_date=s_date,
        end_date=e_date,
        duration=intern.duration if intern else "3 MONTHS",
        mode=intern.mode if intern else "ONLINE",
        intern_id_code=intern.intern_id if intern else certificate.certificate_number,
        issue_date=i_date,
        verification_url=f"https://www.proeduvate.in/verify/{intern.intern_id if intern and intern.intern_id else certificate.certificate_number}",
    )

    return Response(
        content=img_bytes,
        media_type="image/png",
        headers={"Content-Disposition": f'inline; filename="{certificate.certificate_number}.png"'},
    )


class CanvasUploadRequest(BaseModel):
    image_data_url: str


@router.post("/number/{certificate_number}/upload-canvas")
def upload_certificate_canvas_by_number(
    certificate_number: str,
    payload: CanvasUploadRequest,
    db: Session = Depends(get_db),
):
    certificate = (
        db.query(Certificate)
        .options(load_only(*_CERT_META))
        .filter(Certificate.certificate_number == certificate_number.strip())
        .first()
    )

    if not certificate:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Certificate not found",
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

    img_buf = io.BytesIO(png_bytes)
    pdf_buf = io.BytesIO()
    pdf_canvas = canvas.Canvas(pdf_buf, pagesize=landscape(A4))
    pdf_w, pdf_h = landscape(A4)
    pdf_canvas.drawImage(ImageReader(img_buf), 0, 0, width=pdf_w, height=pdf_h)
    pdf_canvas.save()

    pdf_bytes = pdf_buf.getvalue()
    pdf_buf.close()
    img_buf.close()

    certificate.image_data = png_bytes
    certificate.file_data = pdf_bytes
    certificate.file_mime_type = "application/pdf"
    certificate.file_name = f"{certificate.certificate_number}.pdf"
    certificate.file_path = f"/api/v1/certificates/{certificate.id}/download"
    db.commit()

    return {"message": "Captured canvas image and PDF successfully saved to DB record!"}


@router.get("/{certificate_id}/download")
def download_certificate(
    certificate_id: int,
    db: Session = Depends(get_db),
):
    # Full fetch needed — _serve_certificate_pdf reads file_data/image_data blobs
    certificate = _get_or_404_with_blobs(db, certificate_id)
    return _serve_certificate_pdf(certificate, db)


@router.get("/number/{certificate_number}/download")
def download_certificate_by_number(
    certificate_number: str,
    db: Session = Depends(get_db),
):
    certificate = (
        db.query(Certificate)
        .filter(Certificate.certificate_number == certificate_number.strip())
        .first()
    )

    if not certificate:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Certificate not found",
        )

    return _serve_certificate_pdf(certificate, db)


@router.get("/{certificate_id}/image")
def get_certificate_image_by_id(
    certificate_id: int,
    db: Session = Depends(get_db),
):
    certificate = _get_or_404_with_blobs(db, certificate_id)
    return _serve_certificate_image(certificate, db)


@router.get("/number/{certificate_number}/image")
def get_certificate_image_by_number(
    certificate_number: str,
    db: Session = Depends(get_db),
):
    certificate = (
        db.query(Certificate)
        .filter(Certificate.certificate_number == certificate_number.strip())
        .first()
    )

    if not certificate:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Certificate not found",
        )

    return _serve_certificate_image(certificate, db)


@router.post("/number/{certificate_number}/freeze")
def freeze_certificate(
    certificate_number: str,
    payload: CanvasUploadRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    certificate = (
        db.query(Certificate)
        .options(load_only(*_CERT_META))
        .filter(Certificate.certificate_number == certificate_number.strip())
        .first()
    )

    if not certificate:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Certificate not found",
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

    img_buf = io.BytesIO(png_bytes)
    pdf_buf = io.BytesIO()
    pdf_canvas = canvas.Canvas(pdf_buf, pagesize=landscape(A4))
    pdf_w, pdf_h = landscape(A4)
    pdf_canvas.drawImage(ImageReader(img_buf), 0, 0, width=pdf_w, height=pdf_h)
    pdf_canvas.save()

    pdf_bytes = pdf_buf.getvalue()
    pdf_buf.close()
    img_buf.close()

    certificate.image_data = png_bytes
    certificate.file_data = pdf_bytes
    certificate.file_mime_type = "application/pdf"
    certificate.file_name = f"{certificate.certificate_number}.pdf"
    certificate.is_frozen = True
    db.commit()

    try:
        version_manager.bump_version("interns:list")
        version_manager.bump_version("certificates:list")
        version_manager.bump_version("dashboard")
        version_manager.bump_version("verification")
        cache_manager._purge_files("interns", prefix="list_")
        cache_manager._purge_files("certificates", prefix="list_")
        cache_manager._purge_files("dashboard")
        cache_manager._purge_files("verification")
        if certificate.intern_id:
            version_manager.bump_entity("intern", certificate.intern_id)
            cache_manager._purge_files("interns", contains=f"_{certificate.intern_id}.")
    except Exception:
        pass

    return {"message": "Certificate frozen successfully!", "is_frozen": True}


@router.post("/number/{certificate_number}/unfreeze")
def unfreeze_certificate(
    certificate_number: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    # Fetch only intern_id — needed for cache invalidation after the UPDATE
    row = (
        db.query(Certificate.id, Certificate.intern_id)
        .filter(Certificate.certificate_number == certificate_number.strip())
        .first()
    )

    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Certificate not found",
        )

    # Bulk UPDATE — never reads blob columns back into Python
    db.execute(
        update(Certificate)
        .where(Certificate.certificate_number == certificate_number.strip())
        .values(is_frozen=False, image_data=None, file_data=None)
    )
    db.commit()

    try:
        version_manager.bump_version("interns:list")
        version_manager.bump_version("certificates:list")
        version_manager.bump_version("dashboard")
        version_manager.bump_version("verification")
        cache_manager._purge_files("interns", prefix="list_")
        cache_manager._purge_files("certificates", prefix="list_")
        cache_manager._purge_files("dashboard")
        cache_manager._purge_files("verification")
        if row.intern_id:
            version_manager.bump_entity("intern", row.intern_id)
            cache_manager._purge_files("interns", contains=f"_{row.intern_id}.")
    except Exception:
        pass

    return {"message": "Certificate unfrozen successfully!", "is_frozen": False}
