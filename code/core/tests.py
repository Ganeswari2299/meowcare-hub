
from django.test import TestCase, Client
from django.core.cache import cache
from django.contrib.auth.models import User, Group
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from .models import (
    Course,
    CourseMember,
    CourseContent,
    Comment,
    Transaction,
    Enrollment
)


# ==========================================
# 1. Pengujian Model Course
# ==========================================
class CourseModelTest(TestCase):
    def setUp(self):
        self.vet = User.objects.create_user(username="dokter1")

        self.category = Course.objects.create(
            name="Perawatan Anjing",
            description="Panduan perawatan anjing",
            price=150000,
            teacher=self.vet
        )

    def test_course_creation(self):
        category = Course.objects.get(name="Perawatan Anjing")

        self.assertEqual(category.price, 150000)
        self.assertEqual(category.teacher.username, "dokter1")
        self.assertEqual(
            str(category),
            "Perawatan Anjing:150000"
        )


# ==========================================
# 2. Pengujian Model CourseMember
# ==========================================
class CourseMemberModelTest(TestCase):
    def setUp(self):
        self.vet = User.objects.create_user(username="dokter1")
        self.owner = User.objects.create_user(username="pemilik1")

        self.category = Course.objects.create(
            name="Perawatan Kucing",
            teacher=self.vet
        )

    def test_course_member_creation(self):
        member = CourseMember.objects.create(
            course_id=self.category,
            user_id=self.owner,
            roles="std"
        )

        self.assertEqual(member.user_id.username, "pemilik1")
        self.assertEqual(member.roles, "std")


# ==========================================
# 3. Pengujian Model CourseContent
# ==========================================
class CourseContentModelTest(TestCase):
    def setUp(self):
        self.vet = User.objects.create_user(username="dokter1")

        self.category = Course.objects.create(
            name="Perawatan Kucing",
            teacher=self.vet
        )

    def test_course_content_creation(self):
        content = CourseContent.objects.create(
            name="Cara Merawat Kucing",
            course_id=self.category,
            description="Panduan dasar merawat kucing"
        )

        self.assertEqual(content.course_id.name, "Perawatan Kucing")
        self.assertEqual(content.name, "Cara Merawat Kucing")
        self.assertEqual(
            str(content),
            f"[{self.category}] Cara Merawat Kucing"
        )


# ==========================================
# 4. Pengujian Model Comment
# ==========================================
class CommentModelTest(TestCase):
    def setUp(self):
        self.vet = User.objects.create_user(username="dokter1")
        self.owner = User.objects.create_user(username="pemilik1")

        self.category = Course.objects.create(
            name="Perawatan Anjing",
            teacher=self.vet
        )

        self.content = CourseContent.objects.create(
            name="Tips Kesehatan Anjing",
            course_id=self.category
        )

        self.member = CourseMember.objects.create(
            course_id=self.category,
            user_id=self.owner,
            roles="std"
        )

    def test_comment_creation(self):
        comment = Comment.objects.create(
            content_id=self.content,
            member_id=self.member,
            comment="Terima kasih atas panduannya"
        )

        self.assertEqual(
            comment.content_id.name,
            "Tips Kesehatan Anjing"
        )
        self.assertEqual(
            comment.member_id.user_id.username,
            "pemilik1"
        )


# ==========================================
# 5. Pengujian Model Transaction
# ==========================================
class TransactionModelTest(TestCase):
    def setUp(self):
        self.vet = User.objects.create_user(username="dokter1")
        self.owner = User.objects.create_user(username="pemilik1")

        self.category = Course.objects.create(
            name="Konsultasi Hewan",
            price=100000,
            teacher=self.vet
        )

    def test_transaction_creation(self):
        transaction_data = Transaction.objects.create(
            user=self.owner,
            course=self.category,
            total_price=100000,
            status="Pending"
        )

        self.assertEqual(transaction_data.user.username, "pemilik1")
        self.assertEqual(
            transaction_data.course.name,
            "Konsultasi Hewan"
        )
        self.assertEqual(transaction_data.total_price, 100000)
        self.assertEqual(transaction_data.status, "Pending")


# ==========================================
# 6. Pengujian Query Course
# ==========================================
class CourseQueryTest(TestCase):
    def setUp(self):
        self.vet1 = User.objects.create_user(username="dokter1")
        self.vet2 = User.objects.create_user(username="dokter2")

        Course.objects.create(
            name="Perawatan Kucing",
            teacher=self.vet1
        )

        Course.objects.create(
            name="Perawatan Anjing",
            teacher=self.vet2
        )

    def test_course_retrieval_by_teacher(self):
        categories = Course.objects.filter(teacher=self.vet1)

        self.assertEqual(categories.count(), 1)
        self.assertEqual(
            categories.first().name,
            "Perawatan Kucing"
        )


# ==========================================
# 7. Pengujian Validasi Course
# ==========================================
class CourseValidationTest(TestCase):
    def setUp(self):
        self.vet = User.objects.create_user(username="dokter1")

    def test_invalid_price(self):
        course = Course(
            name="Perawatan Anjing",
            description="Panduan perawatan anjing",
            price=-10000,
            teacher=self.vet
        )

        course.save()

        retrieved_course = Course.objects.get(pk=course.pk)

        self.assertEqual(retrieved_course.price, -10000)

    def test_empty_name(self):
        course = Course(
            name="",
            description="Panduan perawatan hewan",
            price=100000,
            teacher=self.vet
        )

        with self.assertRaises(ValidationError):
            course.full_clean()


# ==========================================
# 8. Pengujian Filtering Course
# ==========================================
class CourseFilteringTest(TestCase):
    def setUp(self):
        self.vet = User.objects.create_user(username="dokter1")

        Course.objects.create(
            name="Kursus 1",
            price=10000,
            teacher=self.vet
        )

        Course.objects.create(
            name="Kursus 2",
            price=200000,
            teacher=self.vet
        )

        Course.objects.create(
            name="Kursus 3",
            price=300000,
            teacher=self.vet
        )

    def test_filter_courses_by_price(self):
        courses = Course.objects.filter(price__lt=200000)

        self.assertEqual(courses.count(), 1)
        self.assertEqual(courses.first().name, "Kursus 1")


# ==========================================
# 9. Pengujian Model Enrollment
# ==========================================
class EnrollmentTestCase(TestCase):
    def setUp(self):
        self.teacher = User.objects.create_user(username="dokter1")
        self.student = User.objects.create_user(username="pemilik1")

        self.course = Course.objects.create(
            name="Perawatan Hewan",
            description="Panduan perawatan hewan",
            price=5000,
            teacher=self.teacher
        )

    def test_enrollment_success(self):
        enrollment = Enrollment.objects.create(
            course=self.course,
            student=self.student,
            status="paid"
        )

        self.assertEqual(
            enrollment.course.name,
            "Perawatan Hewan"
        )
        self.assertEqual(
            enrollment.student.username,
            "pemilik1"
        )
        self.assertEqual(enrollment.status, "paid")

    def test_duplicate_enrollment(self):
        Enrollment.objects.create(
            course=self.course,
            student=self.student,
            status="paid"
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Enrollment.objects.create(
                    course=self.course,
                    student=self.student,
                    status="pending"
                )

    def test_course_full(self):
        self.course.max_students = 1
        self.course.save()

        Enrollment.objects.create(
            course=self.course,
            student=self.student,
            status="paid"
        )

        student2 = User.objects.create_user(username="pemilik2")

        enrollment2 = Enrollment(
            course=self.course,
            student=student2,
            status="paid"
        )

        with self.assertRaises(ValidationError):
            enrollment2.save()

        
# ==========================================
# 10. Pengujian API Enrollment
# ==========================================
class EnrollmentAPITestCase(TestCase):

    def setUp(self):
        cache.clear()
        self.client = Client()

        # Membuat akun Admin
        self.admin = User.objects.create_superuser(
            username="admin_test",
            email="admin@test.com",
            password="admin123"
        )

        # Membuat akun Pet Owner
        self.student = User.objects.create_user(
            username="owner_test",
            password="owner123"
        )

        # Membuat akun Dokter Hewan
        self.vet = User.objects.create_user(
            username="vet_test",
            password="vet123"
        )

        veterinarian_group, _ = Group.objects.get_or_create(
            name="Veterinarian"
        )
        self.vet.groups.add(veterinarian_group)

        # Membuat kategori perawatan
        self.course = Course.objects.create(
            name="Grooming Test",
            description="Kategori untuk pengujian API",
            price=50000,
            teacher=self.vet
        )

        self.base_url = "/api/v2"

    def login(self, username, password):
        response = self.client.post(
            f"{self.base_url}/auth/sign-in",
            data={
                "username": username,
                "password": password
            },
            content_type="application/json"
        )

        self.assertEqual(response.status_code, 200)

        access_token = response.json()["access"]

        self.client.defaults["HTTP_AUTHORIZATION"] = (
            f"Bearer {access_token}"
        )

    def test_pet_owner_can_create_enrollment(self):
        self.login("owner_test", "owner123")

        response = self.client.post(
            f"{self.base_url}/enrollments",
            data={"course_id": self.course.id},
            content_type="application/json"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "pending")

    def test_pet_owner_can_view_own_enrollment(self):
        enrollment = Enrollment.objects.create(
            course=self.course,
            student=self.student,
            status="pending"
        )

        self.login("owner_test", "owner123")

        response = self.client.get(
            f"{self.base_url}/enrollments/{enrollment.id}"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["id"], enrollment.id)

    def test_pet_owner_cannot_update_enrollment(self):
        enrollment = Enrollment.objects.create(
            course=self.course,
            student=self.student,
            status="pending"
        )

        self.login("owner_test", "owner123")

        response = self.client.put(
            f"{self.base_url}/enrollments/{enrollment.id}",
            data={"status": "paid"},
            content_type="application/json"
        )

        self.assertEqual(response.status_code, 403)

    def test_veterinarian_cannot_update_enrollment(self):
        enrollment = Enrollment.objects.create(
            course=self.course,
            student=self.student,
            status="pending"
        )

        self.login("vet_test", "vet123")

        response = self.client.put(
            f"{self.base_url}/enrollments/{enrollment.id}",
            data={"status": "paid"},
            content_type="application/json"
        )

        self.assertEqual(response.status_code, 403)

        enrollment.refresh_from_db()
        self.assertEqual(enrollment.status, "pending")

    
    
    def test_admin_can_update_enrollment(self):
        enrollment = Enrollment.objects.create(
            course=self.course,
            student=self.student,
            status="waiting_confirmation",
            payment_proof="payment_proofs/test.pdf"
        )

        self.login("admin_test", "admin123")

        response = self.client.put(
            f"{self.base_url}/enrollments/{enrollment.id}",
            data={"status": "paid"},
            content_type="application/json"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "paid")

        enrollment.refresh_from_db()
        self.assertEqual(enrollment.status, "paid")
        self.assertEqual(enrollment.reviewed_by, self.admin)
        self.assertIsNotNone(enrollment.reviewed_at)

    def test_admin_can_delete_enrollment(self):
        enrollment = Enrollment.objects.create(
            course=self.course,
            student=self.student,
            status="pending"
        )

        self.login("admin_test", "admin123")

        response = self.client.delete(
            f"{self.base_url}/enrollments/{enrollment.id}"
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            Enrollment.objects.filter(id=enrollment.id).exists()
        )

# ==========================================
# 11. Pengujian Akses Modul Perawatan
# ==========================================
class CareModuleAccessAPITestCase(TestCase):

    def setUp(self):
        cache.clear()
        self.client = Client()

        # Membuat akun Admin
        self.admin = User.objects.create_superuser(
            username="admin_module",
            email="admin_module@test.com",
            password="admin123"
        )

        # Membuat akun Pet Owner
        self.student = User.objects.create_user(
            username="owner_module",
            password="owner123"
        )

        # Membuat akun Dokter Hewan
        self.vet = User.objects.create_user(
            username="vet_module",
            password="vet123"
        )

        veterinarian_group, _ = Group.objects.get_or_create(
            name="Veterinarian"
        )
        self.vet.groups.add(veterinarian_group)

        # Membuat kategori perawatan
        self.course = Course.objects.create(
            name="Grooming Module Test",
            description="Kategori pengujian modul",
            price=50000,
            teacher=self.vet
        )

        # Membuat modul pembelajaran
        self.module = CourseContent.objects.create(
            name="Panduan Grooming",
            description="Panduan dasar grooming hewan",
            course_id=self.course
        )

        self.base_url = "/api/v2"

    def login(self, username, password):
        response = self.client.post(
            f"{self.base_url}/auth/sign-in",
            data={
                "username": username,
                "password": password
            },
            content_type="application/json"
        )

        self.assertEqual(response.status_code, 200)

        access_token = response.json()["access"]

        self.client.defaults["HTTP_AUTHORIZATION"] = (
            f"Bearer {access_token}"
        )

    def test_pet_owner_pending_cannot_view_module_list(self):
        Enrollment.objects.create(
            course=self.course,
            student=self.student,
            status="pending"
        )

        self.login("owner_module", "owner123")

        response = self.client.get(
            f"{self.base_url}/courses/{self.course.id}/contents"
        )

        self.assertEqual(response.status_code, 403)

    def test_pet_owner_paid_can_view_module_list(self):
        Enrollment.objects.create(
            course=self.course,
            student=self.student,
            status="paid"
        )

        self.login("owner_module", "owner123")

        response = self.client.get(
            f"{self.base_url}/courses/{self.course.id}/contents"
        )

        self.assertEqual(response.status_code, 200)

    def test_pet_owner_without_enrollment_cannot_view_module_list(self):
        self.login("owner_module", "owner123")

        response = self.client.get(
            f"{self.base_url}/courses/{self.course.id}/contents"
        )

        self.assertEqual(response.status_code, 403)

    def test_pet_owner_pending_cannot_view_module_detail(self):
        Enrollment.objects.create(
            course=self.course,
            student=self.student,
            status="pending"
        )

        self.login("owner_module", "owner123")

        response = self.client.get(
            f"{self.base_url}/contents/{self.module.id}"
        )

        self.assertEqual(response.status_code, 403)

    def test_pet_owner_paid_can_view_module_detail(self):
        Enrollment.objects.create(
            course=self.course,
            student=self.student,
            status="paid"
        )

        self.login("owner_module", "owner123")

        response = self.client.get(
            f"{self.base_url}/contents/{self.module.id}"
        )

        self.assertEqual(response.status_code, 200)

