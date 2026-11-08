from datetime import date

from pydantic import BaseModel


class LorListItem(BaseModel):
    """
    One intern's letter of recommendation.
    """

    intern_id: int
    intern_name: str | None = None
    intern_code: str | None = None
    department: str | None = None
    college: str | None = None
    internship_role: str | None = None
    mentor: str | None = None
    end_date: date | None = None
    status: str | None = None
    verification_status: str | None = None
    file_path: str | None = None
    is_extended: bool | None = False
    reference_number: str | None = None
    issue_date: date | None = None
    start_date: date | None = None
    domain: str | None = None
    is_frozen: bool | None = False
    recipient_name: str | None = None


class LorCreateRequest(BaseModel):
    intern_id: int
    issue_date: date | None = None
    reference_number: str | None = None
    recipient_name: str | None = None
    salutation: str | None = None
    paragraph1: str | None = None
    paragraph2: str | None = None
    paragraph3: str | None = None
    paragraph4: str | None = None
    image_data_url: str | None = None


class LorUpdateRequest(BaseModel):
    issue_date: date | None = None
    reference_number: str | None = None
    recipient_name: str | None = None
    salutation: str | None = None
    paragraph1: str | None = None
    paragraph2: str | None = None
    paragraph3: str | None = None
    paragraph4: str | None = None
    image_data_url: str | None = None


class LorFreezeRequest(BaseModel):
    image_data_url: str
    recipient_name: str | None = None
    reference_number: str | None = None
    issue_date: str | None = None
    salutation: str | None = None
    paragraph1: str | None = None
    paragraph2: str | None = None
    paragraph3: str | None = None
    paragraph4: str | None = None


class LorCanvasUploadRequest(BaseModel):
    image_data_url: str
    reference_number: str | None = None
    issue_date: str | None = None


class LorDetailResponse(BaseModel):
    id: int | None = None
    intern_id: int
    intern_name: str
    intern_code: str | None = None
    department: str | None = None
    college: str | None = None
    domain: str | None = None
    internship_role: str | None = None
    start_date: date | None = None
    end_date: date | None = None
    duration: str | None = None
    mode: str | None = None
    status: str | None = None
    verification_status: str | None = None
    is_extended: bool = False
    original_end_date: date | None = None

    reference_number: str
    recipient_name: str | None = None
    issue_date: date
    salutation: str | None = None
    paragraph1: str | None = None
    paragraph2: str | None = None
    paragraph3: str | None = None
    paragraph4: str | None = None
    file_path: str | None = None
    has_pdf: bool = False
    is_frozen: bool = False
