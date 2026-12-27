from django.shortcuts import render, get_object_or_404, redirect
from django.http import HttpResponse, JsonResponse
from django.contrib.auth.models import User, Group
from .models import Course, CourseContent, CourseMember, Comment, Enrollment
from django.db.models import Max, Min, Avg, Count
from django.db.models.functions import TruncMonth
from django.core import serializers
from django.db.models import Count
from django.contrib.auth.decorators import login_required
from django.utils import timezone


def core(request):
    return HttpResponse("Selamat datang di halaman utama tugas Pertemuan 6!")


def insert_user(request):
    # Membuat data user baru
    user = User.objects.create_user(
        username='usertesting',
        email='usertest@email.com',
        password='password123'
    )
   
    # Format JSON sesuai dengan modul
    data = {
        "message": "User berhasil ditambahkan",
        "id": user.id,
        "username": user.username,
        "email": user.email
    }
   
    # Mengembalikan response JSON dengan pretty print (indent=4)
    return JsonResponse(data, json_dumps_params={'indent': 4})


def insert_course(request):
    return HttpResponse("Fungsi insert_course berhasil dipanggil.")


def user_list(request):
    return HttpResponse("Halaman Daftar User")


def user_json(request):
    data = {"message": "Data JSON dari database"}
    return JsonResponse(data)


def user_detail(request, pk):
    return HttpResponse(f"Detail User dengan ID: {pk}")


def search_user(request):
    return HttpResponse("Halaman Pencarian User")


def update_user(request, pk):
    return HttpResponse(f"Update User dengan ID: {pk}")


def delete_user(request, pk):
    return HttpResponse(f"Hapus User dengan ID: {pk}")


def delete_all_courses(request):
    Course.objects.all().delete()
    return HttpResponse("Semua Course berhasil dihapus.")


def delete_users_except(request, pk):
    return HttpResponse(f"Menghapus semua user kecuali ID: {pk}")


#query relational
def allCourse(request):
    allCourse = Course.objects.all()
    result = []
    for course in allCourse:
        record = {
            'id': course.id,
            'name': course.name,
            'description': course.description,
            'price': course.price,
            'teacher': {
                'id': course.teacher.id,
                'username': course.teacher.username,
                'email': course.teacher.email,
                'fullname': f"{course.teacher.first_name} {course.teacher.last_name}"
            }
        }
        result.append(record)
    return JsonResponse(result, safe=False)


def userCourses(request):
    user = User.objects.get(pk=3)
    courses = Course.objects.filter(teacher=user.id)
    course_data = []
    for course in courses:
        record = {
            'id': course.id,
            'name': course.name,
            'description': course.description,
            'price': course.price
        }
        course_data.append(record)
    result = {
        'id': user.id,
        'username': user.username,
        'email': user.email,
        'fullname': f"{user.first_name} {user.last_name}",
        'courses': course_data
    }
    return JsonResponse(result, safe=False)


def courseStat(request):
    courses = Course.objects.all()
    stats = courses.aggregate(
        max_price=Max('price'),
        min_price=Min('price'),
        avg_price=Avg('price')
    )
    # Menambahkan query sesuai materi Pertemuan 7
    cheapest = Course.objects.filter(price=stats['min_price'])
    expensive = Course.objects.filter(price=stats['max_price'])
    popular = Course.objects.annotate(member_count=Count('coursemember')) \
                            .order_by('-member_count')[:5]
    unpopular = Course.objects.annotate(member_count=Count('coursemember')) \
                              .order_by('member_count')[:5]
   
    result = {
        'course_count': len(courses),
        'courses': stats,
        'cheapest': serializers.serialize('python', cheapest),
        'expensive': serializers.serialize('python', expensive),
        'popular': serializers.serialize('python', popular),
        'unpopular': serializers.serialize('python', unpopular)
    }
   
    return JsonResponse(result, safe=False)


def userStat(request):
    # Semua anggota komunitas selain Admin
    community_members = User.objects.filter(is_staff=False)

    # Pet Owner saja (bukan Admin dan bukan Veterinarian)
    pet_owners = community_members.exclude(
        groups__name__in=['Veterinarian', 'Mentor']
    ).distinct()

    # Pendaftaran kursus lunas milik Pet Owner
    paid_enrollments = Enrollment.objects.filter(
        student__in=pet_owners,
        status='paid'
    )

    # Pet Owner yang sudah mengikuti kursus
    users_with_courses = pet_owners.filter(
        enrollments__status='paid'
    ).distinct()

    # Pet Owner yang belum memiliki pendaftaran lunas
    users_no_courses = pet_owners.exclude(
        enrollments__status='paid'
    ).distinct()

    total_community_members = community_members.count()
    total_pet_owners = pet_owners.count()
    total_enrollments = paid_enrollments.count()

    # Rata-rata pendaftaran kursus per Pet Owner
    avg_enrollments = (
        total_enrollments / total_pet_owners
        if total_pet_owners > 0 else 0
    )

    # Pet Owner paling aktif mengikuti kursus
    top_user_obj = (
        paid_enrollments.values(
            'student__id',
            'student__username',
            'student__email'
        )
        .annotate(total_courses=Count('course', distinct=True))
        .order_by('-total_courses')
        .first()
    )

    top_user_data = None
    if top_user_obj:
        top_user_data = {
            'id': top_user_obj['student__id'],
            'username': top_user_obj['student__username'],
            'email': top_user_obj['student__email'],
            'total_courses': top_user_obj['total_courses']
        }

    # Daftar Pet Owner yang belum mengikuti kursus
    no_courses_list = [{
        'id': u.id,
        'username': u.username,
        'email': u.email
    } for u in users_no_courses]

    result = {
        'total_non_admin_users': total_community_members,
        'total_pet_owners': total_pet_owners,
        'total_users_with_courses': users_with_courses.count(),
        'total_users_without_courses': users_no_courses.count(),
        'average_courses_per_user': avg_enrollments,
        'top_user': top_user_data,
        'users_no_courses': no_courses_list
    }

    return JsonResponse(result, json_dumps_params={'indent': 4}, safe=False)


def courseMemberStat(request):
    courses = Course.objects.filter(description__icontains='python').annotate(member_num=Count('coursemember'))
    course_data = []
    for course in courses:
        record = {
            'id': course.id,
            'name': course.name,
            'price': course.price,
            'member_count': course.member_num
        }
        course_data.append(record)
    result = {'data_count': len(course_data), 'data': course_data}
    return JsonResponse(result, safe=False)

# --- Tambahan View untuk Render HTML Statistik ---
def home_view(request):
    return render(request, 'core/home.html')

def login_view(request):
    return render(request, 'core/login.html')

def register_view(request):
    return render(request, 'core/register.html')
    
def statistik_page(request):
    """Halaman statistik MeowCare Hub"""

    users_detail = User.objects.filter(
    is_staff=False
).prefetch_related(
    'groups'
).order_by('username')

    for user in users_detail:
        if user.is_superuser or user.is_staff:
            user.display_role = "Admin"
        elif user.groups.filter(name="Veterinarian").exists():
            user.display_role = "Dokter Hewan"
        else:
            user.display_role = "Pet Owner"

        monthly_comments = (
            Comment.objects
            .annotate(month=TruncMonth('created_at'))
            .values('month')
            .annotate(total=Count('id'))
            .order_by('month')
        )

        current_year = timezone.now().year

        monthly_activity = [
            next(
                (
                    item['total']
                    for item in monthly_comments
                    if item['month'].month == month
                    and item['month'].year == current_year
                ),
                0
            )
            for month in range(1, 13)
        ]

    context = {
        'total_users': User.objects.filter(is_staff=False).count(),
        'total_courses': Course.objects.count(),
        'total_materials': CourseContent.objects.count(),
        'total_comments': Comment.objects.count(),
        'monthly_activity': monthly_activity,

        'users_detail': users_detail,
        'courses_detail': Course.objects.all().order_by('name'),
        'materials_detail': CourseContent.objects.select_related(
            'course_id'
        ).order_by('name'),
        'comments_detail': Comment.objects.select_related(
            'member_id__user_id',
            'content_id__course_id'
        ).order_by('-created_at'),
    }

    return render(request, 'core/statistik.html', context)

def statistik_from_api_page(request):
    """Render halaman yang mengambil data dari API userStat menggunakan JavaScript"""
    return render(request, 'core/statistik_api.html')

def statistik_user_page(request):
    """Render halaman statistik pengguna MeowCare Hub"""
    return render(request, 'core/statistik_user.html')

def home_stats_api(request):
    """Mengirim data statistik real-time untuk halaman utama"""
    data = {
        'course_count': Course.objects.count(),
        'user_count': User.objects.count(),
        'comment_count': Comment.objects.count(),
    }
    return JsonResponse(data)

def course_list_view(request):
    courses = Course.objects.all()
    context = {
        'courses': courses
    }
    return render(request, 'core/course_list.html', context)

def course_content_list_view(request):
    contents = CourseContent.objects.all()
    context = {
        'contents': contents
    }
    return render(request, 'core/content_list.html', context)

def comment_list_view(request):
    return render(request, 'core/comment_list.html')

def comment_api_view(request):
    return render(request, 'core/comment_api.html')

def user_list_view(request):
    users = User.objects.all()
    context = {
        'users': users
    }
    return render(request, 'core/user_list.html', context)

from django.shortcuts import get_object_or_404

def course_detail_view(request, course_id):
    course = get_object_or_404(Course, id=course_id)
    
    contents = CourseContent.objects.filter(course_id=course)
    
    context = {
        'course': course,
        'contents': contents
    }
    return render(request, 'core/course_detail.html', context)

def courses_api_view(request):
    return render(request, "core/courses_api.html")

def contents_api_view(request):
    return render(request, "core/contents_api.html")

def users_api_view(request):
    return render(request, "core/users_api.html")