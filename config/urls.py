"""
Root URL configuration.

ReCircle ke saare pages core/urls.py mein hain. /admin/ Django ka built-in
admin hai (sirf developer tool); project ka admin panel /dashboard/admin/ aur
/manage/... par custom hai.
"""
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', include('core.urls')),
]

# Development only: uploaded item photos Django khud serve karta hai.
# Production mein Nginx /media/ serve karta hai (docs/DEPLOYMENT_GUIDE.md).
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
