"""Backend de correo con Amazon SES usando el rol de la instancia (sin llaves en el código)."""
import boto3
from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend


class SESEmailBackend(BaseEmailBackend):
    def send_messages(self, email_messages):
        client = boto3.client("ses", region_name=getattr(settings, "AWS_SES_REGION", None) or "us-east-1")
        sent = 0
        for msg in email_messages:
            try:
                client.send_raw_email(
                    Source=msg.from_email,
                    Destinations=msg.recipients(),
                    RawMessage={"Data": msg.message().as_bytes()},
                )
                sent += 1
            except Exception:
                if not self.fail_silently:
                    raise
        return sent
