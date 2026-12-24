
from typing import List

from django.contrib.auth.models import User
from django.shortcuts import get_object_or_404
from django.core.exceptions import ValidationError
from django.db import IntegrityError

from ninja import NinjaAPI, Schema
from ninja.errors import HttpError
from ninja.security import django_auth

from pydantic import field_validator


apiv1 = NinjaAPI(
    title="MeowCare API v1",
    version="1.0.0",
    description="API dasar untuk aplikasi MeowCare"
)


# =========================
# SCHEMA
# =========================

class RegisterSchema(Schema):
    username: str
    password: str
    email: str
    first_name: str = ""
    last_name: str = ""

    @field_validator("username")
    @classmethod
    def validate_username(cls, value):
        if len(value) < 5:
            raise ValueError("Username minimal 5 karakter")
        return value

    @field_validator("password")
    @classmethod
    def validate_password(cls, value):
        if len(value) < 8:
            raise ValueError("Password minimal 8 karakter")

        if not any(char.isalpha() for char in value):
            raise ValueError("Password harus mengandung huruf")

        if not any(char.isdigit() for char in value):
            raise ValueError("Password harus mengandung angka")

        return value


class UserOutSchema(Schema):
    id: int
    username: str
    first_name: str
    last_name: str
    email: str


class UserUpdateSchema(Schema):
    email: str | None = None
    first_name: str | None = None
    last_name: str | None = None
    password: str | None = None


class CalculatorSchema(Schema):
    nil1: float
    opr: str
    nil2: float

class HelloSchema(Schema):
    nama: str
    pesan: str


# =========================
# HELLO API
# =========================

@apiv1.get("/hello/")
def hello(request):
    return {
        "message": "Selamat datang di MeowCare API!"
    }


@apiv1.post("/hello/")
def hello_post(request, data: HelloSchema):
    return {
        "message": "Hello dari MeowCare",
        "data": data.dict()
    }


# =========================
# CALCULATOR API
# =========================

@apiv1.get("/calc/{nil1}/{opr}/{nil2}")
def calculator(request, nil1: float, opr: str, nil2: float):

    if opr == "+":
        result = nil1 + nil2
    elif opr == "-":
        result = nil1 - nil2
    elif opr == "*":
        result = nil1 * nil2
    elif opr == "/":
        if nil2 == 0:
            raise HttpError(400, "Tidak bisa membagi dengan nol")
        result = nil1 / nil2
    else:
        raise HttpError(400, "Operator tidak valid")

    return {
        "nil1": nil1,
        "operator": opr,
        "nil2": nil2,
        "result": result
    }


@apiv1.post("/calc")
def calculator_post(request, data: CalculatorSchema):

    if data.opr == "+":
        result = data.nil1 + data.nil2
    elif data.opr == "-":
        result = data.nil1 - data.nil2
    elif data.opr == "*":
        result = data.nil1 * data.nil2
    elif data.opr == "/":
        if data.nil2 == 0:
            raise HttpError(400, "Tidak bisa membagi dengan nol")
        result = data.nil1 / data.nil2
    else:
        raise HttpError(400, "Operator tidak valid")

    return {
        "result": result
    }


# =========================
# USER REGISTRATION
# =========================

@apiv1.post("/register", response=UserOutSchema, auth=None)
def register(request, data: RegisterSchema):

    if User.objects.filter(username=data.username).exists():
        raise HttpError(400, "Username sudah digunakan")

    if User.objects.filter(email=data.email).exists():
        raise HttpError(400, "Email sudah digunakan")

    try:
        user = User.objects.create_user(
            username=data.username,
            password=data.password,
            email=data.email,
            first_name=data.first_name,
            last_name=data.last_name
        )
    except IntegrityError:
        raise HttpError(400, "Gagal membuat akun")

    # Akun registrasi umum otomatis menjadi Pet Owner.
    # Role Dokter Hewan diberikan oleh Admin melalui pengelolaan akun.

    return user


# =========================
# USER MANAGEMENT
# =========================

@apiv1.get("/users", response=List[UserOutSchema], auth=django_auth)
def list_users(request):

    if not request.user.is_staff:
        raise HttpError(403, "Hanya Admin yang dapat melihat daftar pengguna")

    return User.objects.all()


@apiv1.put("/users/{user_id}", response=UserOutSchema, auth=django_auth)
def update_user(request, user_id: int, data: UserUpdateSchema):

    if request.user.id != user_id and not request.user.is_staff:
        raise HttpError(403, "Anda tidak memiliki akses untuk mengubah akun ini")

    user = get_object_or_404(User, id=user_id)

    update_data = data.dict(exclude_unset=True)

    password = update_data.pop("password", None)

    for field, value in update_data.items():
        setattr(user, field, value)

    if password:
        user.set_password(password)

    user.save()

    return user


@apiv1.delete("/users/{user_id}", auth=django_auth)
def delete_user(request, user_id: int):

    if request.user.id != user_id and not request.user.is_staff:
        raise HttpError(403, "Anda tidak memiliki akses untuk menghapus akun ini")

    user = get_object_or_404(User, id=user_id)

    if user.is_superuser and not request.user.is_superuser:
        raise HttpError(403, "Tidak dapat menghapus akun Superuser")

    user.delete()

    return {
        "message": "Akun berhasil dihapus"
    }
