from django.contrib import admin
from .models import (
    User,
    CareCategory, 
    Course, 
    CourseMember, 
    CourseContent, 
    Comment)

# Kustomisasi Judul & Header Panel Admin MeowCare
admin.site.site_header = "Panel Manajemen MeowCare Hub"
admin.site.site_title = "MeowCare Admin Portal"
admin.site.index_title = "Selamat Datang di Dashboard Pengelola MeowCare"

# Register your models here.
admin.site.register(CourseMember)
admin.site.register(Course)
admin.site.register(CourseContent)
admin.site.register(Comment)
admin.site.register(CareCategory)