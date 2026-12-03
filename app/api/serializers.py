from rest_framework import serializers

from accounts.models import User
from activities.models import Activity, Certificate, Enrollment


class ActivitySerializer(serializers.ModelSerializer):
    organization = serializers.StringRelatedField()
    kind_display = serializers.CharField(source="get_kind_display", read_only=True)
    spots_left = serializers.IntegerField(read_only=True)
    url = serializers.SerializerMethodField()

    class Meta:
        model = Activity
        fields = [
            "id", "title", "kind", "kind_display", "description", "starts_at", "ends_at", "place_name",
            "department", "latitude", "longitude", "capacity", "spots_left", "hours", "meeting_point",
            "what_to_bring", "organization", "status", "url",
        ]
        read_only_fields = ["status", "organization"]

    def get_url(self, obj):
        from django.conf import settings
        return settings.SITE_URL + obj.get_absolute_url()

    def validate(self, data):
        if data.get("ends_at") and data.get("starts_at") and data["ends_at"] <= data["starts_at"]:
            raise serializers.ValidationError({"ends_at": "Debe ser posterior al inicio."})
        return data


class EnrollmentSerializer(serializers.ModelSerializer):
    activity = serializers.StringRelatedField()

    class Meta:
        model = Enrollment
        fields = ["id", "activity", "status", "check_in_at", "check_out_at", "validated", "hours_awarded"]


class CheckSerializer(serializers.Serializer):
    token = serializers.CharField(help_text="Contenido del parámetro t del QR")
    lat = serializers.FloatField(required=False, allow_null=True)
    lng = serializers.FloatField(required=False, allow_null=True)


class StudentHoursActivitySerializer(serializers.Serializer):
    activity = serializers.CharField()
    organization = serializers.CharField()
    date = serializers.DateTimeField()
    hours = serializers.DecimalField(max_digits=4, decimal_places=1)
    certificate = serializers.CharField(allow_null=True)


class StudentHoursSerializer(serializers.Serializer):
    student_id = serializers.CharField(help_text="Carnet")
    name = serializers.CharField()
    university = serializers.CharField()
    total_hours = serializers.DecimalField(max_digits=6, decimal_places=1)
    required_hours = serializers.IntegerField()
    activities = StudentHoursActivitySerializer(many=True)


class CertificateVerifySerializer(serializers.Serializer):
    code = serializers.CharField()
    valid = serializers.BooleanField()
    student = serializers.CharField(allow_null=True)
    activity = serializers.CharField(allow_null=True)
    organization = serializers.CharField(allow_null=True)
    hours = serializers.DecimalField(max_digits=4, decimal_places=1, allow_null=True)
    issued_at = serializers.DateTimeField(allow_null=True)
