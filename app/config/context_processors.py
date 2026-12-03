from django.conf import settings


def site(request):
    return {
        "SITE_URL": settings.SITE_URL,
        "INSTANCE_ID": settings.INSTANCE_ID,
        "INSTANCE_AZ": settings.INSTANCE_AZ,
    }
