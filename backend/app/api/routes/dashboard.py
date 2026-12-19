from fastapi import APIRouter, Depends
from sqlalchemy import case, func
from sqlalchemy.orm import Session, joinedload

from app.core.security import require_admin
from app.db.session import get_db
from app.models.certificate import Certificate
from app.models.intern import Intern
from app.models.user import User

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])


@router.get("/summary")
def dashboard_summary(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    # All status/attendance aggregates in a single query — no Python-side loops
    agg = db.query(
        func.count().label("total"),
        func.sum(case((Intern.status == "Active", 1), else_=0)).label("active"),
        func.sum(case((Intern.status == "Inactive", 1), else_=0)).label("inactive"),
        func.sum(case((Intern.status == "Completed", 1), else_=0)).label("completed"),
        func.sum(case((Intern.verification_status == "Pending", 1), else_=0)).label("pending_verification"),
        func.sum(case((Intern.lor.isnot(None), 1), else_=0)).label("lors_issued"),
        func.coalesce(func.sum(Intern.present_days), 0).label("present"),
        func.coalesce(func.sum(Intern.absent_days), 0).label("absent"),
        func.coalesce(func.sum(Intern.leave_days), 0).label("leave"),
        func.avg(
            case(
                (Intern.working_days > 0, Intern.attendance_percentage),
                else_=None,
            )
        ).label("avg_attendance"),
    ).one()

    certs_issued = db.query(func.count(Certificate.id)).scalar()

    # Monthly intern count grouped in DB
    monthly_rows = (
        db.query(
            func.to_char(Intern.start_date, "YYYY-MM").label("month"),
            func.count().label("count"),
        )
        .filter(Intern.start_date.isnot(None))
        .group_by(func.to_char(Intern.start_date, "YYYY-MM"))
        .order_by(func.to_char(Intern.start_date, "YYYY-MM"))
        .all()
    )

    # Mode distribution grouped in DB
    mode_rows = (
        db.query(
            func.lower(func.trim(Intern.mode)).label("mode"),
            func.count().label("count"),
        )
        .group_by(func.lower(func.trim(Intern.mode)))
        .all()
    )

    # Department distribution grouped in DB
    dept_rows = (
        db.query(
            func.trim(Intern.department).label("department"),
            func.count().label("count"),
        )
        .filter(Intern.department.isnot(None), func.trim(Intern.department) != "")
        .group_by(func.trim(Intern.department))
        .order_by(func.count().desc())
        .all()
    )

    # Latest 5 certificates with intern name via join
    latest_certificates = (
        db.query(Certificate)
        .options(joinedload(Certificate.intern.of_type(Intern)).load_only(Intern.name))
        .order_by(Certificate.id.desc())
        .limit(5)
        .all()
    )

    return {
        "total_interns": agg.total or 0,
        "active_interns": agg.active or 0,
        "inactive_interns": agg.inactive or 0,
        "completed_interns": agg.completed or 0,
        "pending_verification": agg.pending_verification or 0,
        "certificates_issued": certs_issued or 0,
        "lors_issued": agg.lors_issued or 0,
        "average_attendance": round(float(agg.avg_attendance), 1) if agg.avg_attendance else 0,
        "monthly_intern_count": [
            {"month": r.month, "count": r.count} for r in monthly_rows
        ],
        "attendance_distribution": {
            "present": agg.present or 0,
            "absent": agg.absent or 0,
            "leave": agg.leave or 0,
        },
        "internship_mode_distribution": {
            (r.mode or "unspecified"): r.count for r in mode_rows
        },
        "department_distribution": [
            {"department": r.department, "count": r.count} for r in dept_rows
        ],
        "latest_verifications": [
            {
                "certificate_number": c.certificate_number,
                "issue_date": c.issue_date,
                "intern_name": c.intern.name if c.intern else None,
            }
            for c in latest_certificates
        ],
    }
