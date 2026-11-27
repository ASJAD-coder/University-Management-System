from django.contrib import admin
from django.urls import include, path

from accounts.views import google_link_cancelled

urlpatterns = [
    path('admin/', admin.site.urls),
    path(
        'accounts/3rdparty/login/cancelled/',
        google_link_cancelled,
        name='accounts-google-link-cancelled',
    ),
    path('accounts/', include('allauth.urls')),
    path('api/', include('accounts.urls')),
    path('api/', include('academic.urls')),
    path('api/', include('students.urls')),
    path('api/', include('fees.urls')),
    path('api/', include('payments.urls')),
    path('api/', include('audit.urls')),
    path('api/reports/', include('reports.urls')),
]
