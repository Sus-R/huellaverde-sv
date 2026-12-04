from django import forms
from django.contrib.auth.forms import UserCreationForm

from .models import Organization, User


class StyledMixin:
    def _style(self):
        for field in self.fields.values():
            css = "input"
            if isinstance(field.widget, forms.Select):
                css = "input select"
            elif isinstance(field.widget, forms.CheckboxInput):
                css = "checkbox"
            field.widget.attrs.setdefault("class", css)


class InstitucionChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return f"{obj.name} ({obj.short_name})" if obj.short_name else obj.name


class VolunteerSignupForm(StyledMixin, UserCreationForm):
    first_name = forms.CharField(label="Nombres", max_length=150)
    last_name = forms.CharField(label="Apellidos", max_length=150)
    email = forms.EmailField(label="Correo")
    organization = InstitucionChoiceField(
        label="Universidad o institución",
        queryset=Organization.objects.filter(kind=Organization.Kind.UNIVERSITY, verified=True).order_by("name"),
        empty_label="Selecciona tu institución",
    )
    student_id = forms.CharField(label="Carnet", max_length=30)

    class Meta:
        model = User
        fields = ("first_name", "last_name", "username", "email", "organization", "student_id")
        labels = {"username": "Usuario"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style()

    def clean_email(self):
        email = self.cleaned_data["email"].lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("Ya existe una cuenta con ese correo.")
        return email

    def save(self, commit=True):
        user = super().save(commit=False)
        user.role = User.Role.VOLUNTEER
        if commit:
            user.save()
        return user


class OrganizationSignupForm(StyledMixin, UserCreationForm):
    """Registro de una ONG o universidad. Queda pendiente hasta que el administrador la verifica."""

    org_name = forms.CharField(label="Nombre de la organización", max_length=150)
    org_kind = forms.ChoiceField(label="Tipo", choices=Organization.Kind.choices)
    org_website = forms.URLField(label="Sitio web o red social", required=False)
    org_description = forms.CharField(label="¿Qué hace la organización?", widget=forms.Textarea(attrs={"rows": 3}))
    first_name = forms.CharField(label="Nombre del responsable", max_length=150)
    last_name = forms.CharField(label="Apellidos del responsable", max_length=150)
    email = forms.EmailField(label="Correo del responsable")

    class Meta:
        model = User
        fields = ("org_name", "org_kind", "org_website", "org_description", "first_name", "last_name", "username", "email")
        labels = {"username": "Usuario"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style()

    def clean_org_name(self):
        name = self.cleaned_data["org_name"].strip()
        if Organization.objects.filter(name__iexact=name).exists():
            raise forms.ValidationError(
                "Esa organización ya está registrada. Si eres coordinador de esa universidad, "
                "pide al administrador que cree tu cuenta para verificar que trabajas ahí."
            )
        return name

    def save(self, commit=True):
        user = super().save(commit=False)
        kind = self.cleaned_data["org_kind"]
        org = Organization.objects.create(
            name=self.cleaned_data["org_name"],
            kind=kind,
            website=self.cleaned_data.get("org_website", ""),
            description=self.cleaned_data["org_description"],
            contact_email=self.cleaned_data["email"],
            verified=False,
        )
        user.organization = org
        user.role = User.Role.NGO if kind == Organization.Kind.NGO else User.Role.COORDINATOR
        if commit:
            user.save()
        return user


class LoginForm(StyledMixin, forms.Form):
    username = forms.CharField(label="Usuario o correo")
    password = forms.CharField(label="Contraseña", widget=forms.PasswordInput)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style()


class TOTPForm(StyledMixin, forms.Form):
    code = forms.CharField(
        label="Código de 6 dígitos",
        max_length=8,
        widget=forms.TextInput(attrs={"inputmode": "numeric", "autocomplete": "one-time-code", "autofocus": True}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style()
