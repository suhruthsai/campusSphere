"""Finding an account by what people know: name, email, roll number or staff ID."""
from sqlalchemy import or_, select

from backend.app.models.campus import UserModel
from backend.app.models.services import StudentProfileModel


def matches(text: str):
    """A filter for UserModel. A student's roll number can be on the account or on the academic profile."""
    has = lambda column: column.icontains(text.strip(), autoescape=True)   # noqa: E731
    return or_(has(UserModel.name), has(UserModel.email), has(UserModel.roll_no), has(UserModel.staff_id),
               UserModel.id.in_(select(StudentProfileModel.user_id).where(has(StudentProfileModel.roll_no))))
