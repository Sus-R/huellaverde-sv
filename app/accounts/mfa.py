"""MFA con TOTP (RFC 6238): el mismo estándar de Google Authenticator y Microsoft Authenticator."""
import base64
import io

import pyotp
import qrcode
import qrcode.image.svg

ISSUER = "Huella Verde SV"
SESSION_PENDING_USER = "mfa_pending_user_id"
SESSION_PENDING_BACKEND = "mfa_pending_backend"
SESSION_VERIFIED = "mfa_verified"


def new_secret():
    return pyotp.random_base32()


def provisioning_uri(user, secret):
    return pyotp.TOTP(secret).provisioning_uri(name=user.email or user.username, issuer_name=ISSUER)


def verify(secret, code):
    if not secret or not code:
        return False
    code = "".join(ch for ch in str(code) if ch.isdigit())
    # valid_window=1 tolera ±30 s de desfase de reloj del celular
    return pyotp.TOTP(secret).verify(code, valid_window=1)


def qr_svg_data_uri(text):
    img = qrcode.make(text, image_factory=qrcode.image.svg.SvgPathImage, box_size=10, border=2)
    buf = io.BytesIO()
    img.save(buf)
    return "data:image/svg+xml;base64," + base64.b64encode(buf.getvalue()).decode()
