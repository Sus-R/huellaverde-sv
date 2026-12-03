from django import forms
from django.utils import timezone

from accounts.forms import StyledMixin

from .models import Activity, ActivityResult

DEPARTMENTS = [
    "Ahuachapán", "Cabañas", "Chalatenango", "Cuscatlán", "La Libertad", "La Paz", "La Unión", "Morazán",
    "San Miguel", "San Salvador", "San Vicente", "Santa Ana", "Sonsonate", "Usulután",
]


class ActivityForm(StyledMixin, forms.ModelForm):
    department = forms.ChoiceField(label="Departamento", choices=[("", "—")] + [(d, d) for d in DEPARTMENTS], required=False)

    class Meta:
        model = Activity
        fields = [
            "title", "kind", "description", "starts_at", "ends_at", "place_name", "department",
            "latitude", "longitude", "meeting_point", "capacity", "hours", "what_to_bring", "photo",
        ]
        widgets = {
            "starts_at": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
            "ends_at": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
            "description": forms.Textarea(attrs={"rows": 4}),
            "latitude": forms.NumberInput(attrs={"step": "0.000001", "readonly": True}),
            "longitude": forms.NumberInput(attrs={"step": "0.000001", "readonly": True}),
        }
        help_texts = {"latitude": "Haz clic en el mapa o busca el lugar"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style()

    def clean(self):
        data = super().clean()
        s, e = data.get("starts_at"), data.get("ends_at")
        if s and e and e <= s:
            self.add_error("ends_at", "El fin debe ser posterior al inicio.")
        if s and not self.instance.pk and s < timezone.now():
            self.add_error("starts_at", "La actividad debe ser en el futuro.")
        lat, lng = data.get("latitude"), data.get("longitude")
        if lat is not None and not (13.0 <= float(lat) <= 14.5) or lng is not None and not (-90.2 <= float(lng) <= -87.6):
            self.add_error("latitude", "El lugar debe estar en El Salvador.")
        hours = data.get("hours")
        if hours is not None and (hours <= 0 or hours > 12):
            self.add_error("hours", "Entre 0.5 y 12 horas por actividad.")
        cap = data.get("capacity")
        if cap is not None and cap < 1:
            self.add_error("capacity", "El cupo debe ser al menos 1.")
        return data


class ResultForm(StyledMixin, forms.ModelForm):
    class Meta:
        model = ActivityResult
        fields = ["waste_kg", "recyclable_kg", "trees_planted", "area_m2", "notes"]
        widgets = {"notes": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style()

    def clean(self):
        data = super().clean()
        if (data.get("recyclable_kg") or 0) > (data.get("waste_kg") or 0):
            self.add_error("recyclable_kg", "No puede ser mayor que el total de residuos.")
        return data
