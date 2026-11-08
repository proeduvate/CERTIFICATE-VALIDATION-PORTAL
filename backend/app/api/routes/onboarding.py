from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from sqlalchemy import func

from app.core.security import require_admin
from app.db.session import get_db
from app.models.intern import Intern
from app.models.onboarding import OnboardingSubmission
from app.models.user import User
from app.schemas.intern import InternResponse
from app.schemas.onboarding import (
    OnboardingSubmitRequest,
    OnboardingSubmissionResponse,
    OnboardingCompleteRequest,
    OnboardingStatsResponse,
)
from app.core.cache import version_manager, cache_manager

router = APIRouter(prefix="/onboarding", tags=["Onboarding"])


def _clean_url(url: Optional[str]) -> Optional[str]:
    if not url:
        return None
    url = url.strip()
    if not url:
        return None
    if not url.startswith(("http://", "https://")):
        return f"https://{url}"
    return url


# ---------------------------------------------------------------------------
# Public: Candidate submits onboarding form
# ---------------------------------------------------------------------------


@router.post(
    "/submit",
    status_code=status.HTTP_201_CREATED,
)
def submit_onboarding_form(
    payload: OnboardingSubmitRequest,
    db: Session = Depends(get_db),
):
    """
    Open public endpoint for prospective interns to submit onboarding details.
    The submission arrives in the admin onboarding bin for review and assignment.
    """
    clean_email = payload.email.strip().lower()
    clean_name = payload.name.strip()
    clean_mobile = payload.mobile.strip()
    clean_college = payload.college.strip()
    clean_dept = payload.department.strip()
    clean_year = payload.year.strip()
    clean_location = payload.location.strip() if payload.location else None
    clean_linkedin = _clean_url(payload.linkedin)
    clean_github = _clean_url(payload.github)

    # Check if an existing pending submission exists with the same email
    existing_pending = (
        db.query(OnboardingSubmission)
        .filter(
            func.lower(OnboardingSubmission.email) == clean_email,
            OnboardingSubmission.status == "pending",
        )
        .first()
    )

    if existing_pending:
        # Update details in the existing pending submission
        existing_pending.name = clean_name
        existing_pending.mobile = clean_mobile
        existing_pending.dob = payload.dob
        existing_pending.college = clean_college
        existing_pending.department = clean_dept
        existing_pending.year = clean_year
        existing_pending.location = clean_location
        existing_pending.linkedin = clean_linkedin
        existing_pending.github = clean_github
        existing_pending.updated_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(existing_pending)
        submission = existing_pending
    else:
        submission = OnboardingSubmission(
            name=clean_name,
            email=clean_email,
            mobile=clean_mobile,
            dob=payload.dob,
            college=clean_college,
            department=clean_dept,
            year=clean_year,
            location=clean_location,
            linkedin=clean_linkedin,
            github=clean_github,
            status="pending",
        )
        db.add(submission)
        db.commit()
        db.refresh(submission)

    try:
        version_manager.bump_version("onboarding:list")
        version_manager.bump_version("dashboard")
        cache_manager._purge_files("dashboard")
    except Exception:
        pass

    return {
        "status": "success",
        "id": submission.id,
        "name": submission.name,
        "email": submission.email,
        "message": "Your onboarding details have been submitted successfully! The admin team will review and onboard your profile shortly.",
    }


# ---------------------------------------------------------------------------
# Admin: View submissions in the Onboarding Bin
# ---------------------------------------------------------------------------


@router.get(
    "/stats",
    response_model=OnboardingStatsResponse,
)
def get_onboarding_stats(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Returns counts of pending, onboarded, and rejected onboarding applications."""
    pending = (
        db.query(OnboardingSubmission)
        .filter(OnboardingSubmission.status == "pending")
        .count()
    )
    onboarded = (
        db.query(OnboardingSubmission)
        .filter(OnboardingSubmission.status == "onboarded")
        .count()
    )
    rejected = (
        db.query(OnboardingSubmission)
        .filter(OnboardingSubmission.status == "rejected")
        .count()
    )
    total = db.query(OnboardingSubmission).count()

    return OnboardingStatsResponse(
        pending=pending,
        onboarded=onboarded,
        rejected=rejected,
        total=total,
    )


@router.get(
    "/",
    response_model=list[OnboardingSubmissionResponse],
)
def get_onboarding_submissions(
    status_filter: str = Query("pending", alias="status"),
    q: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """
    List onboarding submissions. Defaults to status='pending' (the admin bin).
    """
    query = db.query(OnboardingSubmission)

    if status_filter and status_filter.lower() != "all":
        query = query.filter(func.lower(OnboardingSubmission.status) == status_filter.lower())

    if q and q.strip():
        term = f"%{q.strip().lower()}%"
        query = query.filter(
            func.lower(OnboardingSubmission.name).like(term)
            | func.lower(OnboardingSubmission.email).like(term)
            | func.lower(OnboardingSubmission.college).like(term)
            | func.lower(OnboardingSubmission.department).like(term)
            | func.lower(OnboardingSubmission.mobile).like(term)
        )

    return query.order_by(OnboardingSubmission.id.desc()).all()


@router.get(
    "/{submission_id}",
    response_model=OnboardingSubmissionResponse,
)
def get_onboarding_submission_detail(
    submission_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    submission = (
        db.query(OnboardingSubmission)
        .filter(OnboardingSubmission.id == submission_id)
        .first()
    )
    if not submission:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Onboarding submission not found",
        )
    return submission


# ---------------------------------------------------------------------------
# Admin: Complete onboarding from the bin into the main interns roster
# ---------------------------------------------------------------------------


@router.post(
    "/{submission_id}/onboard",
    status_code=status.HTTP_201_CREATED,
)
def onboard_intern_from_bin(
    submission_id: int,
    payload: OnboardingCompleteRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """
    Promotes an applicant from the onboarding bin into the official active interns directory.
    Combines the candidate's verified submitted details with the admin's assigned organizational fields.
    """
    submission = (
        db.query(OnboardingSubmission)
        .filter(OnboardingSubmission.id == submission_id)
        .first()
    )
    if not submission:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Onboarding submission not found",
        )

    clean_intern_id = payload.intern_id.strip()
    # Check intern_id uniqueness
    clash = (
        db.query(Intern)
        .filter(func.lower(Intern.intern_id) == clean_intern_id.lower())
        .first()
    )
    if clash:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Intern ID '{clean_intern_id}' is already assigned to {clash.name}. Please enter a unique Intern ID.",
        )

    # Use payload fields if provided, fallback to submission details
    final_name = (payload.name or submission.name).strip()
    final_email = (payload.email or submission.email).strip().lower()
    final_mobile = (payload.mobile or submission.mobile).strip()
    final_college = (payload.college or submission.college).strip()
    final_dept = (payload.department or submission.department).strip()
    final_year = (payload.year or submission.year).strip()
    final_dob = payload.dob if payload.dob is not None else submission.dob
    final_location = (payload.location or submission.location or "").strip() or None
    final_linkedin = _clean_url(payload.linkedin or submission.linkedin)
    final_github = _clean_url(payload.github or submission.github)

    if payload.end_date < payload.start_date:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="End date cannot be earlier than start date.",
        )

    new_intern = Intern(
        name=final_name,
        email=final_email,
        mobile=final_mobile,
        intern_id=clean_intern_id,
        dob=final_dob,
        college=final_college,
        department=final_dept,
        year=final_year,
        location=final_location,
        linkedin=final_linkedin,
        github=final_github,
        referral_person=payload.referral_person.strip() if payload.referral_person else None,
        organization=payload.organization.strip() if payload.organization else "ProEduvate",
        internship_role=payload.internship_role.strip(),
        domain=payload.domain.strip(),
        mentor=payload.mentor.strip() if payload.mentor else None,
        mode=payload.mode.strip(),
        status=payload.status.strip() if payload.status else "Active",
        start_date=payload.start_date,
        end_date=payload.end_date,
        duration=payload.duration.strip(),
        responsibilities=payload.responsibilities.strip() if payload.responsibilities else None,
        work_information=payload.work_information.strip() if payload.work_information else None,
        # Attendance defaults
        present_days=0,
        absent_days=0,
        leave_days=0,
        working_days=0,
        holidays=0,
        attendance_percentage=0.0,
        submission_status="Pending to receive",
        verification_status="Pending",
        lor_skipped=False,
    )

    db.add(new_intern)
    db.flush()  # Populates new_intern.id

    # Update onboarding submission state
    submission.status = "onboarded"
    submission.onboarded_at = datetime.now(timezone.utc)
    submission.onboarded_intern_id = new_intern.id

    db.commit()
    db.refresh(new_intern)
    db.refresh(submission)

    try:
        version_manager.bump_version("interns:list")
        version_manager.bump_version("onboarding:list")
        version_manager.bump_version("dashboard")
        cache_manager._purge_files("interns", prefix="list_")
        cache_manager._purge_files("dashboard")
        if new_intern.id:
            version_manager.bump_entity("intern", new_intern.id)
    except Exception:
        pass

    return {
        "message": f"Successfully onboarded {new_intern.name}! The intern is now active in the directory.",
        "intern_id": new_intern.id,
        "intern_code": new_intern.intern_id,
        "name": new_intern.name,
        "email": new_intern.email,
    }


@router.post(
    "/{submission_id}/reject",
)
def reject_onboarding_submission(
    submission_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Marks a submission as rejected / dismissed."""
    submission = (
        db.query(OnboardingSubmission)
        .filter(OnboardingSubmission.id == submission_id)
        .first()
    )
    if not submission:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Onboarding submission not found",
        )

    submission.status = "rejected"
    db.commit()

    try:
        version_manager.bump_version("onboarding:list")
        version_manager.bump_version("dashboard")
    except Exception:
        pass

    return {"message": f"Application from {submission.name} has been rejected."}


@router.delete(
    "/{submission_id}",
)
def delete_onboarding_submission(
    submission_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Permanently deletes a submission from the bin."""
    submission = (
        db.query(OnboardingSubmission)
        .filter(OnboardingSubmission.id == submission_id)
        .first()
    )
    if not submission:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Onboarding submission not found",
        )

    db.delete(submission)
    db.commit()

    try:
        version_manager.bump_version("onboarding:list")
        version_manager.bump_version("dashboard")
    except Exception:
        pass

    return {"message": "Onboarding submission removed successfully."}
