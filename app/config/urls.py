from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView

admin.site.site_header = "Huella Verde SV · Administración"
admin.site.site_title = "Huella Verde SV"

urlpatterns = [
    # El login del admin pasa por nuestro login con MFA
    path("admin/login/", RedirectView.as_view(pattern_name="accounts:login", query_string=True)),
    path("admin/", admin.site.urls),
    path("cuenta/", include("accounts.urls")),
    path("api/v1/", include("api.urls")),
    path("", include("activities.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

handler403 = "activities.views.error_403"
handler404 = "activities.views.error_404"
