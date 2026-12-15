from django.urls import path

from core.views import admin_panel, auth, public, student

app_name = 'core'

urlpatterns = [
    # Public
    path('', public.home, name='home'),

    # Authentication
    path('login/', auth.login_view, name='login'),
    path('register/', auth.register_view, name='register'),
    path('logout/', auth.logout_view, name='logout'),

    # Student
    path('dashboard/', student.dashboard, name='dashboard'),

    # Admin panel
    path('dashboard/admin/', admin_panel.admin_dashboard, name='admin_dashboard'),
    path('manage/categories/', admin_panel.category_list, name='admin_categories'),
    path('manage/categories/add/', admin_panel.category_create, name='admin_category_create'),
    path('manage/categories/<int:category_id>/edit/', admin_panel.category_edit, name='admin_category_edit'),
    path('manage/categories/<int:category_id>/toggle/', admin_panel.category_toggle, name='admin_category_toggle'),
]
