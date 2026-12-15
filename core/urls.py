from django.urls import path

from core.views import admin_panel, auth, items, public, student

app_name = 'core'

urlpatterns = [
    # Public
    path('', public.home, name='home'),
    path('explore/', public.explore, name='explore'),
    path('items/<int:item_id>/', public.item_detail, name='item_detail'),

    # Authentication
    path('login/', auth.login_view, name='login'),
    path('register/', auth.register_view, name='register'),
    path('logout/', auth.logout_view, name='logout'),

    # Student
    path('dashboard/', student.dashboard, name='dashboard'),

    # My items
    path('my-items/', items.my_items, name='my_items'),
    path('items/add/', items.item_create, name='item_create'),
    path('items/<int:item_id>/edit/', items.item_edit, name='item_edit'),
    path('items/<int:item_id>/delete/', items.item_delete, name='item_delete'),

    # Admin panel
    path('dashboard/admin/', admin_panel.admin_dashboard, name='admin_dashboard'),
    path('manage/categories/', admin_panel.category_list, name='admin_categories'),
    path('manage/categories/add/', admin_panel.category_create, name='admin_category_create'),
    path('manage/categories/<int:category_id>/edit/', admin_panel.category_edit, name='admin_category_edit'),
    path('manage/categories/<int:category_id>/toggle/', admin_panel.category_toggle, name='admin_category_toggle'),
]
