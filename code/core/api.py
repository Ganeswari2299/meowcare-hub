from typing import List
from datetime import datetime
from django.contrib.auth.models import User
from django.shortcuts import get_object_or_404
from ninja import NinjaAPI, Schema
from ninja.errors import HttpError
from ninja_simple_jwt.auth.views.api import mobile_auth_router
from ninja_simple_jwt.auth.ninja_auth import HttpJwtAuth

from .models import Course, CourseMember, CourseContent, Comment


# Instance NinjaAPI untuk Pertemuan 9 (diberi urls_namespace unik agar tidak bentrok dengan apiv1 & apiv3)
api = NinjaAPI(
    title="SimpleLMS API - Pertemuan 9",
    version="9.0.0",
    urls_namespace="api_p9",
)

# Tambahkan router autentikasi JWT (/auth/sign-in dan /auth/token-refresh)
api.add_router("/auth/", mobile_auth_router)

# Objek keamanan JWT untuk memproteksi endpoint
apiAuth = HttpJwtAuth()


# --- Schema Input & Output ---

class CourseOut(Schema):
    id: int
    name: str
    description: str
    price: int


class CourseMemberOut(Schema):
    id: int
    course_id: CourseOut
    roles: str
    created_at: datetime


class CommentIn(Schema):
    content_id: int
    comment: str


# --- Endpoint Terproteksi JWT ---

@api.get("mycourses/", auth=apiAuth, response=List[CourseMemberOut])
def get_my_courses(request):
    user = get_object_or_404(User, pk=request.user.id)
    mycourses = CourseMember.objects.filter(user_id=user).select_related("course_id", "user_id")
    return mycourses


@api.post("course/{id}/enroll/", auth=apiAuth, response=CourseMemberOut)
def course_enrollment(request, id: int):
    user = get_object_or_404(User, pk=request.user.id)
    course = get_object_or_404(Course, pk=id)
    enrollment, _ = CourseMember.objects.get_or_create(
        user_id=user,
        course_id=course,
        defaults={"roles": "std"},
    )
    return enrollment


@api.post("comments/", auth=apiAuth)
def post_comment(request, data: CommentIn):
    user = get_object_or_404(User, pk=request.user.id)
    content = CourseContent.objects.filter(id=data.content_id).first()
    if not content:
        raise HttpError(404, "Konten kursus tidak ditemukan")

    coursemember = CourseMember.objects.filter(user_id=user, course_id=content.course_id)
    if coursemember.exists():
        Comment.objects.create(
            comment=data.comment,
            member_id=coursemember.first(),
            content_id=content,
        )
        return {"message": "berhasil"}
    raise HttpError(403, "tidak boleh komentar di sini")