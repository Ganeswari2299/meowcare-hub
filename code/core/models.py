
from django.db import models
from django.contrib.auth.models import User
from django.db.models.signals import pre_delete
from django.dispatch import receiver
from django.core.exceptions import ValidationError
from core.storage import PrivatePaymentProofStorage
from core.storage import PrivateModuleAttachmentStorage

# Model CareCategory (Kategori Utama Pembelajaran)
class CareCategory(models.Model):
    name = models.CharField("Nama Kategori", max_length=100)
    description = models.TextField("Deskripsi", default='-')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Kategori Pembelajaran"
        verbose_name_plural = "Kategori Pembelajaran"

    def __str__(self):
        return self.name

# Model Course (Kursus Pembelajaran)
class Course(models.Model):
    name = models.CharField("Nama Kursus", max_length=100)
    description = models.TextField("Deskripsi", default='-')
    category = models.ForeignKey(
        CareCategory,
        verbose_name="Kategori Pembelajaran",
        on_delete=models.PROTECT,
        related_name="courses",
        null=True,
        blank=True
    )
    price = models.IntegerField("Biaya", default=10000)
    max_students = models.PositiveIntegerField(
    "Maksimal Peserta",
    null=True,
    blank=True,
    default=None
)
    image = models.ImageField("Gambar", null=True, blank=True)
    teacher = models.ForeignKey(
        User,
        verbose_name="Pengelola / Dokter",
        on_delete=models.RESTRICT
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Kursus"
        verbose_name_plural = "Kursus"

    def __str__(self):
        return f"{self.name}:{self.price}"


# Model CourseMember (Member / Pelanggan MeowCare)
ROLE_OPTIONS = [('std', "Member"), ('ast', "Staff Ahli")]


class CourseMember(models.Model):
    course_id = models.ForeignKey(
        Course,
        verbose_name="Kursus",
        on_delete=models.RESTRICT
    )
    user_id = models.ForeignKey(
        User,
        verbose_name="Member",
        on_delete=models.RESTRICT
    )
    roles = models.CharField(
        "Peran",
        max_length=3,
        choices=ROLE_OPTIONS,
        default='std'
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Member Staff"
        verbose_name_plural = "Member Staff"

    def __str__(self):
        return f"{self.course_id} - {self.user_id}"


# Model CourseContent (Modul Panduan & Tips)
class CourseContent(models.Model):
    name = models.CharField("Judul Modul / Tips", max_length=200)
    description = models.TextField("Deskripsi", default='-')
    video_url = models.CharField(
        'URL Video',
        max_length=200,
        null=True,
        blank=True
    )
    file_attachment = models.FileField(
        "Lampiran File",
        upload_to="module_attachments/",
        storage=PrivateModuleAttachmentStorage(),
        null=True,
        blank=True
    )
    course_id = models.ForeignKey(
        Course,
        verbose_name="Kursus",
        on_delete=models.RESTRICT
    )
    parent_id = models.ForeignKey(
        "self",
        verbose_name="Induk Modul",
        on_delete=models.RESTRICT,
        null=True,
        blank=True
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Modul Panduan & Tips"
        verbose_name_plural = "Modul Panduan & Tips"

    def __str__(self):
        return f"[{self.course_id}] {self.name}"

@receiver(pre_delete, sender=CourseContent)
def delete_course_content_attachment(sender, instance, **kwargs):
    if instance.file_attachment:
        instance.file_attachment.delete(save=False)

# Model Comment (Diskusi / Komentar Pet Lovers)
class Comment(models.Model):
    content_id = models.ForeignKey(
        CourseContent,
        verbose_name="Modul Panduan",
        on_delete=models.CASCADE
    )
    member_id = models.ForeignKey(
        CourseMember,
        verbose_name="Member",
        on_delete=models.CASCADE
    )
    comment = models.TextField('Komentar Diskusi')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Diskusi / Komentar"
        verbose_name_plural = "Diskusi / Komentar"

    def __str__(self):
        return (
            "Komen: "
            + self.content_id.name
            + " - "
            + self.member_id.user_id.username
        )


# Model Transaction (Transaksi Pembayaran)
class Transaction(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    course = models.ForeignKey(Course, on_delete=models.CASCADE)
    total_price = models.DecimalField(max_digits=10, decimal_places=2)
    status = models.CharField(max_length=50, default="Pending")
    created_at = models.DateTimeField(auto_now_add=True)


# Model Enrollment (Pendaftaran Kursus / Perawatan)
class Enrollment(models.Model):
    STATUS_CHOICES = (
        ('pending', 'Menunggu Pembayaran'),
        ('waiting_confirmation', 'Menunggu Konfirmasi'),
        ('paid', 'Lunas'),
    )

    course = models.ForeignKey(
        Course,
        on_delete=models.CASCADE,
        related_name='enrollments'
    )
    student = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='enrollments'
    )
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='pending'
    )

    payment_proof = models.FileField(
        "Bukti Pembayaran",
        upload_to="payment_proofs/",
        storage=PrivatePaymentProofStorage(),
        null=True,
        blank=True
    )

    submitted_at = models.DateTimeField(
        "Waktu Upload Bukti",
        null=True,
        blank=True
    )

    reviewed_at = models.DateTimeField(
        "Waktu Verifikasi",
        null=True,
        blank=True
    )

    reviewed_by = models.ForeignKey(
        User,
        verbose_name="Admin Pemeriksa",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="verified_enrollments"
    )

    class Meta:
        unique_together = ('course', 'student')

    def save(self, *args, **kwargs):
        if self._state.adding:
            if (
                self.course.max_students is not None
                and self.course.enrollments.count() >= self.course.max_students
            ):
                raise ValidationError("Course is full.")

        super().save(*args, **kwargs)

@receiver(pre_delete, sender=Enrollment)
def delete_enrollment_payment_proof(sender, instance, **kwargs):
    if instance.payment_proof:
        instance.payment_proof.delete(save=False)
