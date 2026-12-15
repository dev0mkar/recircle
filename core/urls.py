from django.urls import path

from core.views import admin_panel, auth, items, public, sharing, student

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
    path('profile/', student.profile, name='profile'),
    path('profile/password/', student.password_change, name='password_change'),

    # My items
    path('my-items/', items.my_items, name='my_items'),
    path('items/add/', items.item_create, name='item_create'),
    path('items/<int:item_id>/edit/', items.item_edit, name='item_edit'),
    path('items/<int:item_id>/delete/', items.item_delete, name='item_delete'),

    # Sharing requests
    path('items/<int:item_id>/request/', sharing.request_create, name='request_create'),
    path('requests/sent/', sharing.sent_requests, name='sent_requests'),
    path('requests/received/', sharing.received_requests, name='received_requests'),
    path('requests/<int:request_id>/', sharing.request_detail, name='request_detail'),
    path('requests/<int:request_id>/accept/', sharing.request_accept, name='request_accept'),
    path('requests/<int:request_id>/reject/', sharing.request_reject, name='request_reject'),
    path('requests/<int:request_id>/cancel/', sharing.request_cancel, name='request_cancel'),
    path('requests/<int:request_id>/handover/', sharing.request_handover, name='request_handover'),
    path('requests/<int:request_id>/return/', sharing.request_return, name='request_return'),

    # Admin panel
    path('dashboard/admin/', admin_panel.admin_dashboard, name='admin_dashboard'),
    path('manage/categories/', admin_panel.category_list, name='admin_categories'),
    path('manage/categories/add/', admin_panel.category_create, name='admin_category_create'),
    path('manage/categories/<int:category_id>/edit/', admin_panel.category_edit, name='admin_category_edit'),
    path('manage/categories/<int:category_id>/toggle/', admin_panel.category_toggle, name='admin_category_toggle'),
    path('manage/users/', admin_panel.user_list, name='admin_users'),
    path('manage/users/<int:user_id>/', admin_panel.user_detail, name='admin_user_detail'),
    path('manage/users/<int:user_id>/toggle/', admin_panel.user_toggle_active, name='admin_user_toggle'),
    path('manage/items/', admin_panel.item_list, name='admin_items'),
    path('manage/items/<int:item_id>/archive/', admin_panel.item_archive, name='admin_item_archive'),
    path('manage/requests/', admin_panel.request_list, name='admin_requests'),
    path('manage/requests/<int:request_id>/', admin_panel.request_detail, name='admin_request_detail'),
    path('manage/reports/', admin_panel.reports, name='admin_reports'),
]
