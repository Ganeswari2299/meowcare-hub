from ninja import Schema



class UserSchema(Schema):
    id: int
    username: str
    email: str | None = None
    first_name: str | None = None
    last_name: str | None = None
    is_staff: bool = False
    is_superuser: bool = False
    is_veterinarian: bool = False

    @staticmethod
    def resolve_is_veterinarian(obj):
        return obj.groups.filter(name="Veterinarian").exists()

    class Config:
        from_orm = True


class UserCreateSchema(Schema):
    username: str
    password: str
    email: str | None = None
    first_name: str | None = None
    last_name: str | None = None


class UserUpdateSchema(Schema):
    username: str | None = None
    password: str | None = None
    email: str | None = None
    first_name: str | None = None
    last_name: str | None = None