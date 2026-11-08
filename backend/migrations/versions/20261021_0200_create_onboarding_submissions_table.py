"""create onboarding_submissions table

Revision ID: n2j12345674o
Revises: m1i12345673n
Create Date: 2026-10-21 19:35:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'n2j12345674o'
down_revision: Union[str, Sequence[str], None] = 'm1i12345673n'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS onboarding_submissions (
            id SERIAL PRIMARY KEY,
            name VARCHAR(100) NOT NULL,
            email VARCHAR(100) NOT NULL,
            mobile VARCHAR(50) NOT NULL,
            dob DATE,
            college VARCHAR(200) NOT NULL,
            department VARCHAR(100) NOT NULL,
            year VARCHAR(20) NOT NULL,
            location VARCHAR(100),
            linkedin VARCHAR(255),
            github VARCHAR(255),
            status VARCHAR(50) NOT NULL DEFAULT 'pending',
            notes TEXT,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
            onboarded_at TIMESTAMP WITH TIME ZONE,
            onboarded_intern_id INTEGER REFERENCES interns(id) ON DELETE SET NULL
        );
        CREATE INDEX IF NOT EXISTS ix_onboarding_submissions_email ON onboarding_submissions(email);
        CREATE INDEX IF NOT EXISTS ix_onboarding_submissions_status ON onboarding_submissions(status);
        CREATE INDEX IF NOT EXISTS ix_onboarding_submissions_id ON onboarding_submissions(id);
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS onboarding_submissions CASCADE;")
