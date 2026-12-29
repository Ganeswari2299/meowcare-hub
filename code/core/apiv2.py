import time
import hashlib

from typing import List, Optional, Any
from datetime import datetime

from django.utils import timezone
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.http import FileResponse, JsonResponse
from django.core.cache import cache
from django.contrib.auth import authenticate
from django.contrib.auth.signals import user_logged_in
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError

from ninja import NinjaAPI, Router, Schema, FilterSchema, Field, Query, Form, File
from ninja.files import UploadedFile
from ninja.errors import HttpError, AuthenticationError
from ninja.throttling import AnonRateThrottle, AuthRateThrottle
from ninja.pagination import paginate, PaginationBase

from ninja_simple_jwt.auth.ninja_auth import HttpJwtAuth
from ninja_simple_jwt.auth.views.schemas import (
    MobileSignInResponse,
    MobileTokenRefreshRequest,
    MobileTokenRefreshResponse,
    SignInRequest,
)
from ninja_simple_jwt.jwt.token_operations import (
    get_refresh_token_for_user,
    get_access_token_for_user,
    get_access_token_from_refresh_token,
)
from ninja_simple_jwt.utils import make_authentication_params

from jwt.exceptions import PyJWTError

from .models import CareCategory, Course, CourseContent, Enrollment, Comment, CourseMember
from django.contrib.auth.models import User, Group

# ==========================================
# 1. KONFIGURASI API V2
# ==========================================

apiv2 = NinjaAPI(
    title="MeowCare API v2",
    version="2.0.0",
    urls_namespace="api_v2",
    throttle=[
        AnonRateThrottle("10/m"),
        AuthRateThrottle("20/m"),
    ],
)


# ==========================================
# LOGIN THROTTLING
# Maksimal 5 kali gagal, blokir 60 detik
# ==========================================

login_auth_router = Router()


def get_login_cache_keys(request, username):
    forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR", "")

    if forwarded_for:
        ip_address = forwarded_for.split(",")[0].strip()
    else:
        ip_address = request.META.get("REMOTE_ADDR", "unknown")

    identity = f"{username.strip().lower()}:{ip_address}"
    identity_hash = hashlib.sha256(identity.encode("utf-8")).hexdigest()

    return (
        f"login_failed_{identity_hash}",
        f"login_locked_{identity_hash}",
    )


@login_auth_router.post(
    "/sign-in",
    response=MobileSignInResponse,
    url_name="mobile_signin",
)
def mobile_sign_in(request, payload: SignInRequest):
    payload_data = payload.dict()
    username = payload_data.get("username", "")

    failed_key, locked_key = get_login_cache_keys(
        request, username
    )

    print(
        "LOGIN DEBUG:",
        "username=", username,
        "REMOTE_ADDR=", request.META.get("REMOTE_ADDR"),
        "X_FORWARDED_FOR=", request.META.get("HTTP_X_FORWARDED_FOR"),
    )

    locked_until = cache.get(locked_key)

    if locked_until:
        remaining = max(1, int(locked_until - time.time()))

        return JsonResponse(
            {
                "detail": (
                    "Terlalu banyak percobaan login gagal. "
                    f"Coba lagi dalam {remaining} detik."
                )
            },
            status=429,
            headers={"Retry-After": str(remaining)},
        )

    user = authenticate(
        request,
        **make_authentication_params(payload_data)
    )

    if user is None:
        attempts = cache.get(failed_key, 0) + 1

        cache.set(failed_key, attempts, timeout=60)

        if attempts >= 5:
            locked_until = time.time() + 60

            cache.set(
                locked_key,
                locked_until,
                timeout=60,
            )

            return JsonResponse(
                {
                    "detail": (
                        "Terlalu banyak percobaan login gagal. "
                        "Login diblokir selama 60 detik."
                    )
                },
                status=429,
                headers={"Retry-After": "60"},
            )

        raise AuthenticationError()

    cache.delete(failed_key)
    cache.delete(locked_key)

    user_logged_in.send(
        sender=user.__class__,
        request=request,
        user=user,
    )

    refresh_token, _ = get_refresh_token_for_user(user)
    access_token, _ = get_access_token_for_user(user)

    return {
        "refresh": refresh_token,
        "access": access_token,
    }


@login_auth_router.post(
    "/token-refresh",
    response=MobileTokenRefreshResponse,
    url_name="mobile_token_refresh",
)
def mobile_token_refresh(request, payload: MobileTokenRefreshRequest):
    payload_data = payload.dict()

    try:
        access_token, _ = get_access_token_from_refresh_token(
            payload_data["refresh"]
        )
    except PyJWTError:
        raise AuthenticationError()

    return {"access": access_token}


apiv2.add_router("/auth/", login_auth_router)


# ==========================================
# AUTHENTIKASI API
# ==========================================

apiAuth = HttpJwtAuth()


class UserProfileOut(Schema):
    id: int
    email: str = ""
    first_name: str = ""
    last_name: str = ""
    is_staff: bool
    is_superuser: bool
    is_veterinarian: bool
    is_mentor: bool

    @staticmethod
    def resolve_is_veterinarian(obj):
        return obj.groups.filter(name="Veterinarian").exists()

    @staticmethod
    def resolve_is_mentor(obj):
        return obj.groups.filter(name="Mentor").exists()


class UserSelfUpdateIn(Schema):
    username: Optional[str] = None
    email: Optional[str] = None
    first_name: Optional[str] = None
    last_name: Optional[str] = None


class PasswordChangeIn(Schema):
    old_password: str
    new_password: str


class CommentIn(Schema):
    content_id: int
    comment: str


class CommentOut(Schema):
    id: int
    user_id: int
    content_id: int
    username: str
    course_name: str
    content_name: str
    comment: str
    created_at: datetime

    @staticmethod
    def resolve_user_id(obj):
        return obj.member_id.user_id_id

    @staticmethod
    def resolve_content_id(obj):
        return obj.content_id_id

    @staticmethod
    def resolve_username(obj):
        return obj.member_id.user_id.username

    @staticmethod
    def resolve_course_name(obj):
        return obj.content_id.course_id.name

    @staticmethod
    def resolve_content_name(obj):
        return obj.content_id.name

# ==========================================
# 2. HELPER ROLE DAN HAK AKSES
# ==========================================

def get_user(request):
    user = getattr(request, "user", None)

    if not user or not getattr(user, "is_authenticated", False):
        raise HttpError(401, "Silakan login terlebih dahulu.")

    user_id = getattr(user, "id", None)

    db_user = User.objects.filter(id=user_id).first()

    if db_user is None:
        raise HttpError(401, "Pengguna tidak ditemukan.")

    return db_user


def is_admin(user):
    return bool(
        getattr(user, "is_superuser", False)
        or getattr(user, "is_staff", False)
    )


def is_veterinarian(user):
    if not getattr(user, "is_authenticated", False):
        return False

    user_id = getattr(user, "id", None)

    if not user_id:
        return False

    from django.contrib.auth.models import User

    try:
        real_user = User.objects.get(id=user_id)
        return real_user.groups.filter(
            name="Veterinarian"
        ).exists()
    except User.DoesNotExist:
        return False


def is_mentor(user):
    if not getattr(user, "is_authenticated", False):
        return False

    user_id = getattr(user, "id", None)

    if not user_id:
        return False

    from django.contrib.auth.models import User

    try:
        real_user = User.objects.get(id=user_id)
        return real_user.groups.filter(
            name="Mentor"
        ).exists()
    except User.DoesNotExist:
        return False

def can_manage_course(user, course):
    if is_admin(user):
        return True

    return (
        (is_veterinarian(user) or is_mentor(user))
        and course.teacher_id == user.id
    )


def require_admin_or_vet(user):
    if not is_admin(user) and not is_veterinarian(user):
        raise HttpError(
            403,
            "Hanya Admin dan Dokter Hewan yang dapat melakukan tindakan ini."
        )


def require_course_manager(user, course):
    if not can_manage_course(user, course):
        raise HttpError(
            403,
            "Anda tidak memiliki izin mengelola kategori ini."
        )

def require_admin(user):
    if not is_admin(user):
        raise HttpError(
            403,
            "Hanya Admin yang dapat mengelola pengguna."
        )

@apiv2.get(
    "/auth/me",
    response=UserProfileOut,
    auth=apiAuth,
    tags=["Autentikasi"]
)
def get_current_user_profile(request):
    from django.contrib.auth.models import User

    user = get_user(request)

    return User.objects.get(id=user.id)

# Mengubah profil pengguna yang sedang login
@apiv2.put(
    "/auth/me",
    response=UserProfileOut,
    auth=apiAuth,
    tags=["Autentikasi"]
)
def update_current_user_profile(request, data: UserSelfUpdateIn):

    user = get_user(request)

    if data.username is not None:

        if User.objects.filter(
            username=data.username
        ).exclude(id=user.id).exists():

            raise HttpError(400, "Username sudah digunakan.")

        user.username = data.username

    if data.email is not None:
        user.email = data.email

    if data.first_name is not None:
        user.first_name = data.first_name

    if data.last_name is not None:
        user.last_name = data.last_name

    user.save()

    return user

# Mengubah password pengguna yang sedang login
@apiv2.put(
    "/auth/change-password",
    auth=apiAuth,
    tags=["Autentikasi"]
)
def change_current_user_password(request, data: PasswordChangeIn):

    user = get_user(request)

    # Memeriksa password lama
    if not user.check_password(data.old_password):
        raise HttpError(400, "Password lama tidak sesuai.")

    # Memeriksa password baru
    try:
        validate_password(data.new_password, user)
    except ValidationError as e:
        raise HttpError(400, "; ".join(e.messages))

    # Menyimpan password baru dengan hashing Django
    user.set_password(data.new_password)
    user.save()

    return {
        "message": "Password berhasil diubah."
    }

# ==========================================
# 3. SCHEMA OUTPUT
# ==========================================

class UserOut(Schema):
    id: int
    username: str
    email: Optional[str] = None

class UserManagementOut(Schema):
    id: int
    username: str
    email: str = ""
    first_name: str = ""
    last_name: str = ""
    is_staff: bool
    is_superuser: bool
    role: str

    @staticmethod
    def resolve_role(obj):
        if obj.is_staff or obj.is_superuser:
            return "Admin"

        if obj.groups.filter(name="Veterinarian").exists():
            return "Dokter Hewan"
        
        if obj.groups.filter(name="Mentor").exists():
            return "Mentor"

        return "Pet Owner"


class UserCreateIn(Schema):
    username: str
    password: str
    email: str = ""
    first_name: str = ""
    last_name: str = ""
    role: str = "Pet Owner"

class UserUpdateIn(Schema):
    username: Optional[str] = None
    password: Optional[str] = None
    email: Optional[str] = None
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    role: Optional[str] = None

class CareCategoryOut(Schema):
    id: int
    name: str
    description: str
    price: int
    category_id: Optional[int] = None
    image: Optional[str] = None
    teacher: Optional[UserOut] = None
    created_at: datetime
    updated_at: datetime


class CareCategoryIn(Schema):
    name: str
    description: str
    price: int = Field(..., ge=0)
    category_id: Optional[int] = None
    teacher_id: Optional[int] = None

# Schema Kategori Utama Pembelajaran
class LearningCategoryOut(Schema):
    id: int
    name: str
    description: str
    created_at: datetime
    updated_at: datetime


class LearningCategoryIn(Schema):
    name: str
    description: str

class EnrollmentOut(Schema):
    id: int
    course_id: int
    course_name: str
    student_id: int
    student_name: str
    status: str
    payment_proof: Optional[str] = None
    submitted_at: Optional[datetime] = None
    reviewed_at: Optional[datetime] = None
    reviewed_by_id: Optional[int] = None

    @staticmethod
    def resolve_course_name(obj):
        return obj.course.name

    @staticmethod
    def resolve_student_name(obj):
        return obj.student.username

    @staticmethod
    def resolve_payment_proof(obj):
        if obj.payment_proof:
            return f"/api/v2/enrollments/{obj.id}/payment-proof"
        return None

    @staticmethod
    def resolve_reviewed_by_id(obj):
        return obj.reviewed_by_id

class EnrollmentIn(Schema):
    course_id: int

class EnrollmentUpdateIn(Schema):
    status: str

class CareModuleOut(Schema):
    id: int
    course_id: int
    name: str
    description: str
    video_url: Optional[str] = None
    file_attachment: Optional[str] = None
    parent_id: Optional[int] = None
    created_at: datetime
    updated_at: datetime

    @staticmethod
    def resolve_file_attachment(obj):
        if obj.file_attachment:
            return f"/api/v2/contents/{obj.id}/attachment"
        return None

    @staticmethod
    def resolve_course_id(obj):
        return obj.course_id_id

    @staticmethod
    def resolve_parent_id(obj):
        return obj.parent_id_id


class CareModuleIn(Schema):
    name: str
    description: str = "-"
    video_url: Optional[str] = None
    parent_id: Optional[int] = None


# ==========================================
# 4. CUSTOM PAGINATION
# ==========================================

class CustomPagination(PaginationBase):

    class Input(Schema):
        skip: int = Field(0, ge=0)
        limit: int = Field(5, ge=1, le=50)

    class Output(Schema):
        items: List[Any]
        total: int
        per_page: int

    def paginate_queryset(self, queryset, pagination: Input, **params):

        skip = pagination.skip
        limit = pagination.limit

        total = queryset.count()

        return {
            "items": list(queryset[skip:skip + limit]),
            "total": total,
            "per_page": limit,
        }


# ==========================================
# 5. FILTER DAN SORTING KATEGORI
# ==========================================

class CareCategoryFilter(FilterSchema):

    search: Optional[str] = Field(
        None,
        q=["name__icontains", "description__icontains"]
    )

    price: Optional[int] = None
    price_gte: Optional[int] = None
    price_lte: Optional[int] = None

    def filter_price(self, value):
        return Q(price=value) if value is not None else Q()

    def filter_price_gte(self, value):
        return Q(price__gte=value) if value is not None else Q()

    def filter_price_lte(self, value):
        return Q(price__lte=value) if value is not None else Q()


ALLOWED_SORTS = [
    "id",
    "-id",
    "name",
    "-name",
    "price",
    "-price",
    "created_at",
    "-created_at",
]


def apply_sort(queryset, sort):

    if sort not in ALLOWED_SORTS:
        sort = "id"

    return queryset.order_by(sort)

# ==========================================
# API DISKUSI DAN KOMENTAR
# ==========================================

@apiv2.get(
    "/comments",
    response=List[CommentOut],
    tags=["Diskusi"]
)
def list_comments(request):

    comments = Comment.objects.select_related(
        "member_id__user_id",
        "content_id__course_id"
    ).order_by("-created_at")

    return comments

@apiv2.post(
    "/comments",
    response=CommentOut,
    auth=apiAuth,
    tags=["Diskusi"]
)
def create_comment(request, data: CommentIn):
    user = get_user(request)

    # Validasi isi komentar
    if not data.comment.strip():
        raise HttpError(400, "Komentar tidak boleh kosong.")

    # Cari modul pembelajaran
    content = get_object_or_404(
        CourseContent,
        id=data.content_id
    )

    # Validasi akses komentar berdasarkan role
    if is_admin(user):
        pass

    elif is_veterinarian(user):
        if not can_manage_course(user, content.course_id):
            raise HttpError(
                403,
                "Anda hanya dapat berkomentar pada kursus yang Anda kelola."
            )

    else:
        enrollment = Enrollment.objects.filter(
            course=content.course_id,
            student=user,
            status="paid"
        ).first()

        if not enrollment:
            raise HttpError(
                403,
                "Anda harus melunasi kursus sebelum memberikan komentar."
            )

    # Cari atau buat relasi member
    member = CourseMember.objects.filter(
        course_id=content.course_id,
        user_id=user
    ).first()

    if not member:
        member = CourseMember.objects.create(
            course_id=content.course_id,
            user_id=user,
            roles="std"
        )

    # Simpan komentar
    new_comment = Comment.objects.create(
        content_id=content,
        member_id=member,
        comment=data.comment.strip()
    )

    return new_comment

@apiv2.put(
    "/comments/{comment_id}",
    response=CommentOut,
    auth=apiAuth,
    tags=["Diskusi"]
)
def update_comment(request, comment_id: int, data: CommentIn):
    user = get_user(request)

    comment_obj = get_object_or_404(
        Comment.objects.select_related("member_id__user_id"),
        id=comment_id
    )

    # Hanya pemilik komentar atau Admin yang boleh mengedit
    is_owner = comment_obj.member_id.user_id_id == user.id

    if not is_owner and not is_admin(user):
        raise HttpError(
            403,
            "Anda tidak memiliki izin mengedit komentar ini."
        )

    if not data.comment.strip():
        raise HttpError(400, "Komentar tidak boleh kosong.")

    # Ubah isi komentar
    comment_obj.comment = data.comment.strip()
    comment_obj.save()

    return comment_obj

@apiv2.delete(
    "/comments/{comment_id}",
    auth=apiAuth,
    tags=["Diskusi"]
)
def delete_comment(request, comment_id: int):
    user = get_user(request)

    comment_obj = get_object_or_404(
        Comment.objects.select_related("member_id__user_id"),
        id=comment_id
    )

    # Hanya pemilik komentar atau Admin yang boleh menghapus
    is_owner = comment_obj.member_id.user_id_id == user.id

    if not is_owner and not is_admin(user):
        raise HttpError(
            403,
            "Anda tidak memiliki izin menghapus komentar ini."
        )

    comment_obj.delete()

    return {
        "message": "Komentar berhasil dihapus."
    }

# ==========================================
# 6. API KURSUS PEMBELAJARAN
# ==========================================
# Menampilkan daftar mentor (Dokter Hewan)
@apiv2.get(
    "/mentors",
    response=List[UserOut],
    auth=apiAuth,
    tags=["Kursus"]
)
def list_course_mentors(request):
    user = get_user(request)

    if not (
        is_admin(user)
        or is_veterinarian(user)
        or is_mentor(user)
    ):
        raise HttpError(
            403,
            "Hanya Admin, Mentor, dan Dokter Hewan yang dapat melakukan tindakan ini."
        )

    mentors = User.objects.filter(
        groups__name__in=["Mentor", "Veterinarian"]
    ).order_by("username").distinct()

    return mentors

# Semua pengguna dapat melihat kategori
@apiv2.get(
    "/courses",
    response=List[CareCategoryOut],
    tags=["Kursus"]
)
@paginate(CustomPagination)
def list_care_categories(
    request,
    filters: CareCategoryFilter = Query(...),
    sort: Optional[str] = "id",
):

    qs = Course.objects.select_related("teacher").all()

    qs = filters.filter(qs)

    return apply_sort(qs, sort)


# Melihat kategori dengan autentikasi
@apiv2.get(
    "/courses-auth",
    response=List[CareCategoryOut],
    auth=apiAuth,
    tags=["Kursus"]
)
@paginate(CustomPagination)
def list_care_categories_auth(
    request,
    filters: CareCategoryFilter = Query(...),
    sort: Optional[str] = "id",
    only_mine: bool = False,
):

    user = get_user(request)

    qs = Course.objects.select_related("teacher").all()

    if only_mine and not is_admin(user):
        if not (is_veterinarian(user) or is_mentor(user)):
            raise HttpError(403, "Fitur ini khusus Mentor dan Dokter Hewan.")

        qs = qs.filter(teacher=user)

    qs = filters.filter(qs)

    return apply_sort(qs, sort)


# Detail kategori
@apiv2.get(
    "/courses/{course_id}",
    response=CareCategoryOut,
    auth=apiAuth,
    tags=["Kursus"]
)
def get_care_category_detail(request, course_id: int):

    get_user(request)

    return get_object_or_404(
        Course.objects.select_related("teacher"),
        id=course_id
    )


# Membuat kategori
@apiv2.post(
    "/courses",
    response=CareCategoryOut,
    auth=apiAuth,
    tags=["Kursus"]
)

def create_care_category(request, data: CareCategoryIn):

    user = get_user(request)

    require_admin_or_vet(user)

    if data.category_id is not None:
        get_object_or_404(CareCategory, id=data.category_id)

    from django.contrib.auth.models import User

    # Jika Admin membuat kursus, mentor dipilih dari daftar Dokter Hewan
    if is_admin(user):

        if data.teacher_id is None:
            raise HttpError(400, "Silakan pilih mentor kursus.")

        teacher = get_object_or_404(
            User.objects.filter(
                groups__name__in=["Mentor", "Veterinarian"]
            ),
            id=data.teacher_id
        )

    # Jika Dokter Hewan membuat kursus, mentor otomatis dirinya sendiri
    else:
        teacher = User.objects.get(id=user.id)

        if data.teacher_id is not None and data.teacher_id != teacher.id:
            raise HttpError(403, "Dokter Hewan hanya dapat menjadi mentor untuk kursusnya sendiri.")

    category = Course.objects.create(
        name=data.name,
        description=data.description,
        price=data.price,
        category_id=data.category_id,
        teacher=teacher
    )

    return category

# Mengubah kategori
@apiv2.put(
    "/courses/{course_id}",
    response=CareCategoryOut,
    auth=apiAuth,
    tags=["Kursus"]
)

def update_care_category(
    request,
    course_id: int,
    data: CareCategoryIn
):

    user = get_user(request)

    category = get_object_or_404(Course, id=course_id)

    require_course_manager(user, category)

    if data.category_id is not None:
        get_object_or_404(CareCategory, id=data.category_id)

    # Admin dapat mengganti mentor kursus
    if is_admin(user):

        if data.teacher_id is not None:
            from django.contrib.auth.models import User

            category.teacher = get_object_or_404(
                User.objects.filter(
                    groups__name__in=["Mentor", "Veterinarian"]
                ),
                id=data.teacher_id
            )

    # Dokter Hewan tidak dapat mengganti mentor kursus
    elif data.teacher_id is not None and data.teacher_id != category.teacher_id:
        raise HttpError(
            403,
            "Dokter Hewan tidak dapat mengganti mentor kursus."
        )

    category.name = data.name
    category.description = data.description
    category.price = data.price
    category.category_id = data.category_id

    category.save()

    return category

# Menghapus kategori
@apiv2.delete(
    "/courses/{course_id}",
    auth=apiAuth,
    tags=["Kursus"]
)
def delete_care_category(request, course_id: int):

    user = get_user(request)

    category = get_object_or_404(Course, id=course_id)

    require_course_manager(user, category)

    category.delete()

    return {
        "message": "Kursus berhasil dihapus."
    }


# ==========================================
# 6A. API KATEGORI UTAMA PEMBELAJARAN
# ==========================================

# Semua pengguna dapat melihat daftar kategori pembelajaran
@apiv2.get(
    "/learning-categories",
    response=List[LearningCategoryOut],
    tags=["Kategori Pembelajaran"]
)
def list_learning_categories(request):

    return CareCategory.objects.all().order_by("id")


# Semua pengguna dapat melihat detail kategori pembelajaran
@apiv2.get(
    "/learning-categories/{category_id}",
    response=LearningCategoryOut,
    tags=["Kategori Pembelajaran"]
)
def get_learning_category_detail(request, category_id: int):

    return get_object_or_404(
        CareCategory,
        id=category_id
    )


# Admin dapat menambahkan kategori pembelajaran
@apiv2.post(
    "/learning-categories",
    response=LearningCategoryOut,
    auth=apiAuth,
    tags=["Kategori Pembelajaran"]
)
def create_learning_category(request, data: LearningCategoryIn):

    user = get_user(request)

    if not is_admin(user):
        raise HttpError(
            403,
            "Hanya Admin yang dapat menambahkan kategori pembelajaran."
        )

    category = CareCategory.objects.create(
        name=data.name,
        description=data.description
    )

    return category


# Admin dapat mengubah kategori pembelajaran
@apiv2.put(
    "/learning-categories/{category_id}",
    response=LearningCategoryOut,
    auth=apiAuth,
    tags=["Kategori Pembelajaran"]
)
def update_learning_category(
    request,
    category_id: int,
    data: LearningCategoryIn
):

    user = get_user(request)

    if not is_admin(user):
        raise HttpError(
            403,
            "Hanya Admin yang dapat mengubah kategori pembelajaran."
        )

    category = get_object_or_404(
        CareCategory,
        id=category_id
    )

    category.name = data.name
    category.description = data.description
    category.save()

    return category


# Admin dapat menghapus kategori pembelajaran
@apiv2.delete(
    "/learning-categories/{category_id}",
    auth=apiAuth,
    tags=["Kategori Pembelajaran"]
)
def delete_learning_category(request, category_id: int):

    user = get_user(request)

    if not is_admin(user):
        raise HttpError(
            403,
            "Hanya Admin yang dapat menghapus kategori pembelajaran."
        )

    category = get_object_or_404(
        CareCategory,
        id=category_id
    )

    category.delete()

    return {
        "message": "Kategori pembelajaran berhasil dihapus."
    }


# ==========================================
# 7. API MODUL PERAWATAN
# ==========================================

# Pet Owner, Dokter Hewan, dan Admin dapat membaca daftar modul
@apiv2.get(
    "/courses/{course_id}/contents",
    response=List[CareModuleOut],
    auth=apiAuth,
    tags=["Modul Perawatan"]
)
@paginate(CustomPagination)


def list_care_modules(request, course_id: int):

    user = get_user(request)

    category = get_object_or_404(Course, id=course_id)

    # Admin dapat membaca semua modul
    if is_admin(user):
        pass

    # Dokter Hewan dan Mentor hanya dapat membaca kursus yang dikelola
    elif is_veterinarian(user) or is_mentor(user):
        if not can_manage_course(user, category):
            raise HttpError(
                403,
                "Anda tidak memiliki akses ke materi kategori ini."
            )

    # Pet Owner harus sudah melunasi pembayaran
    else:
        has_paid_enrollment = Enrollment.objects.filter(
            course=category,
            student=user,
            status="paid"
        ).exists()

        if not has_paid_enrollment:
            raise HttpError(
                403,
                "Anda harus menyelesaikan pembayaran untuk mengakses materi."
            )

    return CourseContent.objects.filter(
        course_id=category
    ).select_related("course_id", "parent_id").order_by("id")



# Detail modul dengan pembatasan akses berdasarkan role
@apiv2.get(
    "/contents/{content_id}",
    response=CareModuleOut,
    auth=apiAuth,
    tags=["Modul Perawatan"]
)

def get_care_module_detail(request, content_id: int):

    user = get_user(request)

    module = get_object_or_404(
        CourseContent.objects.select_related(
            "course_id",
            "parent_id"
        ),
        id=content_id
    )

    category = module.course_id

    # Admin dapat membaca semua modul
    if is_admin(user):
        pass

    # Dokter Hewan dan Mentor hanya dapat membaca modul kursus yang dikelola
    elif is_veterinarian(user) or is_mentor(user):
        if not can_manage_course(user, category):
            raise HttpError(
                403,
                "Anda tidak memiliki akses ke materi kategori ini."
            )

    # Pet Owner harus sudah melunasi pembayaran
    else:
        has_paid_enrollment = Enrollment.objects.filter(
            course=category,
            student=user,
            status="paid"
        ).exists()

        if not has_paid_enrollment:
            raise HttpError(
                403,
                "Anda harus menyelesaikan pembayaran untuk mengakses materi."
            )

    return module

# Membuka lampiran PDF dengan pemeriksaan hak akses
@apiv2.get(
    "/contents/{content_id}/attachment",
    auth=apiAuth,
    tags=["Modul Perawatan"]
)
def download_care_module_attachment(request, content_id: int):

    # Memeriksa identitas pengguna
    user = get_user(request)

    # Mengambil modul
    module = get_object_or_404(
        CourseContent.objects.select_related("course_id"),
        id=content_id
    )

    # Memeriksa hak akses berdasarkan role
    category = module.course_id

    if is_admin(user):
        pass

    elif is_veterinarian(user) or is_mentor(user):
        if not can_manage_course(user, category):
            raise HttpError(
                403,
                "Anda tidak memiliki akses ke lampiran ini."
            )

    else:
        has_paid_enrollment = Enrollment.objects.filter(
            course=category,
            student=user,
            status="paid"
        ).exists()

        if not has_paid_enrollment:
            raise HttpError(
                403,
                "Anda harus menyelesaikan pembayaran untuk mengakses lampiran."
            )

    # Memastikan lampiran tersedia
    if not module.file_attachment:
        raise HttpError(404, "Lampiran PDF tidak ditemukan.")

    # Mengirim file PDF
    return FileResponse(
        module.file_attachment.open("rb"),
        content_type="application/pdf",
        as_attachment=False,
        filename="lampiran-modul.pdf"
    )

# Membuat modul
@apiv2.post(
    "/courses/{course_id}/contents",
    response=CareModuleOut,
    auth=apiAuth,
    tags=["Modul Perawatan"]
)
def create_care_module(
    request,
    course_id: int,
    data: CareModuleIn
):

    user = get_user(request)

    category = get_object_or_404(Course, id=course_id)

    require_course_manager(user, category)

    parent = None

    if data.parent_id is not None:

        parent = get_object_or_404(
            CourseContent,
            id=data.parent_id,
            course_id=category
        )

    module = CourseContent.objects.create(
        name=data.name,
        description=data.description,
        video_url=data.video_url,
        course_id=category,
        parent_id=parent
    )

    return module


# Mengubah modul
@apiv2.put(
    "/contents/{content_id}",
    response=CareModuleOut,
    auth=apiAuth,
    tags=["Modul Perawatan"]
)
def update_care_module(
    request,
    content_id: int,
    data: CareModuleIn
):

    user = get_user(request)

    module = get_object_or_404(
        CourseContent.objects.select_related("course_id"),
        id=content_id
    )

    category = module.course_id

    require_course_manager(user, category)

    parent = None

    if data.parent_id is not None:

        if data.parent_id == module.id:
            raise HttpError(400, "Modul tidak dapat menjadi induknya sendiri.")

        parent = get_object_or_404(
            CourseContent,
            id=data.parent_id,
            course_id=category
        )

    module.name = data.name
    module.description = data.description
    module.video_url = data.video_url
    module.parent_id = parent

    module.save()

    return module


# Mengunggah lampiran PDF modul
@apiv2.post(
    "/contents/{content_id}/attachment",
    auth=apiAuth,
    tags=["Modul Perawatan"]
)
def upload_care_module_attachment(
    request,
    content_id: int,
    file: File[UploadedFile]
):
    user = get_user(request)

    module = get_object_or_404(
        CourseContent.objects.select_related("course_id"),
        id=content_id
    )

    require_course_manager(user, module.course_id)

    # Memeriksa ekstensi file
    if not file.name.lower().endswith(".pdf"):
        raise HttpError(400, "Lampiran harus berupa file PDF.")

    # Membatasi ukuran maksimal 10 MB
    if file.size > 10 * 1024 * 1024:
        raise HttpError(400, "Ukuran PDF maksimal 10 MB.")

    # Memeriksa format PDF
    if file.read(5) != b"%PDF-":
        raise HttpError(400, "File yang diunggah bukan PDF yang valid.")

    file.seek(0)

    # Menyimpan nama lampiran lama
    old_file_name = (
        module.file_attachment.name
        if module.file_attachment
        else None
    )

    # Menyimpan lampiran baru
    module.file_attachment.save(file.name, file, save=True)

    # Menghapus file lama jika diganti
    if old_file_name and old_file_name != module.file_attachment.name:
        module.file_attachment.storage.delete(old_file_name)

    return {
        "message": "Lampiran PDF berhasil diunggah.",
        "file_attachment": f"/api/v2/contents/{module.id}/attachment"
    }


# Menghapus modul
@apiv2.delete(
    "/contents/{content_id}",
    auth=apiAuth,
    tags=["Modul Perawatan"]
)
def delete_care_module(request, content_id: int):

    user = get_user(request)

    module = get_object_or_404(
        CourseContent.objects.select_related("course_id"),
        id=content_id
    )

    require_course_manager(user, module.course_id)

    module.delete()

    return {
        "message": "Modul perawatan berhasil dihapus."
    }

    # ==========================================
# 6. MANAJEMEN USER
# ==========================================

# Menampilkan daftar seluruh pengguna
@apiv2.get(
    "/users",
    response=List[UserManagementOut],
    auth=apiAuth,
    tags=["Manajemen User"]
)
def list_users(request):

    user = get_user(request)
    require_admin(user)

    users = User.objects.all().order_by("id")

    return users

# Menambahkan pengguna baru
@apiv2.post(
    "/users",
    response=UserManagementOut,
    auth=apiAuth,
    tags=["Manajemen User"]
)
def create_user(request, data: UserCreateIn):

    admin = get_user(request)
    require_admin(admin)

    # Memeriksa username
    if User.objects.filter(username=data.username).exists():
        raise HttpError(400, "Username sudah digunakan.")

    # Memeriksa role
    allowed_roles = ["Admin", "Dokter Hewan", "Mentor", "Pet Owner"]

    if data.role not in allowed_roles:
        raise HttpError(400, "Role tidak valid.")

    # Membuat pengguna
    new_user = User(
        username=data.username,
        email=data.email,
        first_name=data.first_name,
        last_name=data.last_name,
    )

    try:
        validate_password(data.password, new_user)
    except ValidationError as e:
        raise HttpError(400, "; ".join(e.messages))

    new_user.set_password(data.password)

    # Menentukan hak akses
    if data.role == "Admin":
        new_user.is_staff = True
        new_user.is_superuser = True
    else:
        new_user.is_staff = False
        new_user.is_superuser = False

    new_user.save()

        # Mengatur Group
    if data.role == "Dokter Hewan":
        veterinarian_group, created = Group.objects.get_or_create(
            name="Veterinarian"
        )
        new_user.groups.add(veterinarian_group)

    elif data.role == "Mentor":
        mentor_group, created = Group.objects.get_or_create(
            name="Mentor"
        )
        new_user.groups.add(mentor_group)

    return new_user

    # Mengubah data pengguna
@apiv2.put(
    "/users/{user_id}",
    response=UserManagementOut,
    auth=apiAuth,
    tags=["Manajemen User"]
)
def update_user(request, user_id: int, data: UserUpdateIn):

    admin = get_user(request)
    require_admin(admin)

    target_user = get_object_or_404(User, id=user_id)

    # Admin tidak boleh mengedit akun Pet Owner
    if (
        not target_user.is_staff
        and not target_user.is_superuser
        and not target_user.groups.filter(
            name__in=["Veterinarian", "Mentor"]
        ).exists()
    ):
        raise HttpError(
            403,
            "Akun Pet Owner tidak dapat diedit melalui Manajemen User."
        )

    # Memeriksa username jika diubah
    if data.username is not None:
        if User.objects.filter(
            username=data.username
        ).exclude(id=user_id).exists():
            raise HttpError(400, "Username sudah digunakan.")

        target_user.username = data.username

    if data.email is not None:
        target_user.email = data.email

    if data.first_name is not None:
        target_user.first_name = data.first_name

    if data.last_name is not None:
        target_user.last_name = data.last_name

    # Mengubah password jika diisi
    if data.password:
        try:
            validate_password(data.password, target_user)
        except ValidationError as e:
            raise HttpError(400, "; ".join(e.messages))

        target_user.set_password(data.password)

    # Mengubah role jika dikirim
    if data.role is not None:

        allowed_roles = ["Admin", "Dokter Hewan", "Mentor", "Pet Owner"]

        if data.role not in allowed_roles:
            raise HttpError(400, "Role tidak valid.")

        # Mengatur status Admin
        if data.role == "Admin":
            target_user.is_staff = True
            target_user.is_superuser = True
        else:
            target_user.is_staff = False
            target_user.is_superuser = False

        # Mengatur Group
        veterinarian_group, created = Group.objects.get_or_create(
            name="Veterinarian"
        )

        mentor_group, created = Group.objects.get_or_create(
            name="Mentor"
        )

        target_user.groups.remove(veterinarian_group, mentor_group)

        if data.role == "Dokter Hewan":
            target_user.groups.add(veterinarian_group)

        elif data.role == "Mentor":
            target_user.groups.add(mentor_group)

    target_user.save()
    
    return target_user

    # Menghapus pengguna
@apiv2.delete(
    "/users/{user_id}",
    auth=apiAuth,
    tags=["Manajemen User"]
)

def delete_user(request, user_id: int):

    admin = get_user(request)
    require_admin(admin)

    target_user = get_object_or_404(User, id=user_id)

    # Mencegah Admin menghapus akun sendiri
    if target_user.id == admin.id:
        raise HttpError(
            400,
            "Admin tidak dapat menghapus akun sendiri."
        )

    target_user.delete()

    return {
        "message": "Pengguna berhasil dihapus."
    }

# ==========================================
# 9. API ENROLLMENT MANAGEMENT
# ==========================================

# Melihat daftar pendaftaran
@apiv2.get(
    "/enrollments",
    response=List[EnrollmentOut],
    auth=apiAuth,
    tags=["Manajemen Enrollment"]
)
def list_enrollments(request):

    user = get_user(request)

    enrollments = Enrollment.objects.select_related(
        "course",
        "student"
    ).all()

    if is_admin(user):
        return enrollments

    if is_veterinarian(user) or is_mentor(user):
        return enrollments.filter(course__teacher=user)

    return enrollments.filter(student=user)

# Membuat pendaftaran
@apiv2.post(
    "/enrollments",
    response=EnrollmentOut,
    auth=apiAuth,
    tags=["Manajemen Enrollment"]
)
def create_enrollment(request, data: EnrollmentIn):

    user = get_user(request)

    if not user.is_active:
        raise HttpError(403, "Akun tidak aktif.")
    
    if is_admin(user) or is_veterinarian(user):
        raise HttpError(
            403,
            "Hanya Pet Owner yang dapat mendaftar kursus."
        )

    course = get_object_or_404(Course, id=data.course_id)

    if Enrollment.objects.filter(
        course=course,
        student=user
    ).exists():
        raise HttpError(400, "Anda sudah terdaftar pada kategori ini.")

    try:
        enrollment = Enrollment.objects.create(
            course=course,
            student=user,
            status="pending"
        )
    except ValidationError as e:
        raise HttpError(400, str(e))

    return enrollment

# Mengunggah bukti pembayaran enrollment
@apiv2.post(
    "/enrollments/{enrollment_id}/payment-proof",
    auth=apiAuth,
    tags=["Manajemen Enrollment"]
)
def upload_payment_proof(
    request,
    enrollment_id: int,
    file: File[UploadedFile]
):
    user = get_user(request)

    enrollment = get_object_or_404(
        Enrollment.objects.select_related("course", "student"),
        id=enrollment_id
    )

    # Hanya Pet Owner pemilik pendaftaran
    if is_admin(user) or is_veterinarian(user):
        raise HttpError(
            403,
            "Fitur upload bukti pembayaran khusus Pet Owner."
        )

    if enrollment.student_id != user.id:
        raise HttpError(
            403,
            "Anda tidak memiliki akses ke pendaftaran ini."
        )

    # Bukti hanya dapat diunggah saat menunggu pembayaran
    if enrollment.status != "pending":
        raise HttpError(
            400,
            "Bukti pembayaran hanya dapat diunggah saat menunggu pembayaran."
        )

    # Memeriksa ekstensi file
    filename = file.name.lower()

    allowed_extensions = (".pdf", ".jpg", ".jpeg", ".png")

    if not filename.endswith(allowed_extensions):
        raise HttpError(
            400,
            "Format bukti harus PDF, JPG, JPEG, atau PNG."
        )

    # Maksimal 5 MB
    if file.size > 5 * 1024 * 1024:
        raise HttpError(
            400,
            "Ukuran bukti pembayaran maksimal 5 MB."
        )

    # Memeriksa tanda tangan file
    file_header = file.read(8)
    file.seek(0)

    valid_file = False

    if filename.endswith(".pdf"):
        valid_file = file_header.startswith(b"%PDF-")
    elif filename.endswith((".jpg", ".jpeg")):
        valid_file = file_header.startswith(b"\xff\xd8\xff")
    elif filename.endswith(".png"):
        valid_file = file_header.startswith(
            b"\x89PNG\r\n\x1a\n"
        )

    if not valid_file:
        raise HttpError(
            400,
            "Isi file tidak sesuai dengan format yang dipilih."
        )

    # Menyimpan bukti pembayaran
    enrollment.payment_proof.save(
        file.name,
        file,
        save=False
    )

    enrollment.status = "waiting_confirmation"
    enrollment.submitted_at = timezone.now()
    enrollment.reviewed_at = None
    enrollment.reviewed_by = None

    enrollment.save()

    return {
        "success": True,
        "message": "Bukti pembayaran berhasil diunggah. Menunggu konfirmasi Admin.",
        "status": enrollment.status,
        "payment_proof": f"/api/v2/enrollments/{enrollment.id}/payment-proof"
    }

# Membuka bukti pembayaran dengan pemeriksaan hak akses
@apiv2.get(
    "/enrollments/{enrollment_id}/payment-proof",
    auth=apiAuth,
    tags=["Pendaftaran"]
)
def download_payment_proof(request, enrollment_id: int):

    user = get_user(request)

    enrollment = get_object_or_404(
        Enrollment.objects.select_related("course", "student"),
        id=enrollment_id
    )

    # Admin dapat melihat semua bukti pembayaran
    if is_admin(user):
        pass

    # Dokter Hewan dan Mentor hanya dapat melihat
    # bukti pembayaran dari kursus yang dikelolanya
    elif is_veterinarian(user):
        if not can_manage_course(user, enrollment.course):
            raise HttpError(
                403,
                "Anda tidak memiliki akses ke bukti pembayaran ini."
            )

    # Pet Owner hanya dapat melihat bukti miliknya sendiri
    elif enrollment.student_id != user.id:
        raise HttpError(
            403,
            "Anda tidak memiliki akses ke bukti pembayaran ini."
        )

    if not enrollment.payment_proof:
        raise HttpError(
            404,
            "Bukti pembayaran tidak ditemukan."
        )

    filename = enrollment.payment_proof.name.lower()

    if filename.endswith(".pdf"):
        content_type = "application/pdf"
    elif filename.endswith((".jpg", ".jpeg")):
        content_type = "image/jpeg"
    elif filename.endswith(".png"):
        content_type = "image/png"
    else:
        content_type = "application/octet-stream"

    return FileResponse(
        enrollment.payment_proof.open("rb"),
        content_type=content_type,
        as_attachment=False,
        filename="bukti-pembayaran"
    )

# Melihat detail pendaftaran
@apiv2.get(
    "/enrollments/{enrollment_id}",
    response=EnrollmentOut,
    auth=apiAuth,
    tags=["Manajemen Enrollment"]
)
def get_enrollment_detail(request, enrollment_id: int):

    user = get_user(request)

    enrollment = get_object_or_404(
        Enrollment.objects.select_related("course", "student"),
        id=enrollment_id
    )

    if is_admin(user):
        return enrollment

    if is_veterinarian(user):
        if enrollment.course.teacher_id != user.id:
            raise HttpError(403, "Anda tidak memiliki akses ke pendaftaran ini.")

        return enrollment

    if enrollment.student_id != user.id:
        raise HttpError(403, "Anda tidak memiliki akses ke pendaftaran ini.")

    return enrollment


# Mengubah status pendaftaran
@apiv2.put(
    "/enrollments/{enrollment_id}",
    response=EnrollmentOut,
    auth=apiAuth,
    tags=["Manajemen Enrollment"]
)

def update_enrollment(request, enrollment_id: int, data: EnrollmentUpdateIn):

    user = get_user(request)

    enrollment = get_object_or_404(
        Enrollment.objects.select_related("course", "student"),
        id=enrollment_id
    )

    if not is_admin(user):
        raise HttpError(
            403,
            "Hanya Admin yang dapat mengubah status pembayaran."
        )

    if data.status != "paid":
        raise HttpError(
            400,
            "Admin hanya dapat menyetujui pembayaran."
        )

    if enrollment.status != "waiting_confirmation":
        raise HttpError(
            400,
            "Pendaftaran belum menunggu konfirmasi pembayaran."
        )

    if not enrollment.payment_proof:
        raise HttpError(
            400,
            "Bukti pembayaran belum diunggah."
        )

    enrollment.status = "paid"
    enrollment.reviewed_at = timezone.now()
    enrollment.reviewed_by = user

    enrollment.save(update_fields=[
        "status",
        "reviewed_at",
        "reviewed_by"
    ])

    return enrollment


# Menghapus pendaftaran
@apiv2.delete(
    "/enrollments/{enrollment_id}",
    auth=apiAuth,
    tags=["Manajemen Enrollment"]
)
def delete_enrollment(request, enrollment_id: int):

    user = get_user(request)

    enrollment = get_object_or_404(
        Enrollment.objects.select_related("course", "student"),
        id=enrollment_id
    )

    require_admin(user)

    enrollment.delete()

    return {
        "success": True,
        "message": "Pendaftaran berhasil dihapus."
    }
