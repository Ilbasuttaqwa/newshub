import re
from urllib.parse import urlsplit

from flask_wtf import FlaskForm
from wtforms import (
    BooleanField,
    IntegerField,
    PasswordField,
    StringField,
    SubmitField,
    TextAreaField,
)
from wtforms.validators import (
    DataRequired,
    Length,
    NumberRange,
    Optional,
    ValidationError,
)


class AdminLoginForm(FlaskForm):
    username = StringField(
        "Nama pengguna",
        validators=[DataRequired(), Length(max=120)],
    )
    password = PasswordField("Kata sandi", validators=[DataRequired()])
    submit = SubmitField("Masuk")


class SourceForm(FlaskForm):
    name = StringField("Nama sumber", validators=[DataRequired(), Length(max=120)])
    homepage_url = StringField(
        "URL beranda", validators=[DataRequired(), Length(max=2048)]
    )
    feed_url = StringField(
        "URL RSS/Atom", validators=[DataRequired(), Length(max=2048)]
    )
    tos_url = StringField(
        "URL ketentuan penggunaan", validators=[Optional(), Length(max=2048)]
    )
    license_notes = TextAreaField(
        "Catatan lisensi/izin", validators=[Optional(), Length(max=1000)]
    )
    fetch_interval_minutes = IntegerField(
        "Interval pengambilan (menit)",
        validators=[DataRequired(), NumberRange(min=15, max=43200)],
        default=30,
    )
    permission_verified = BooleanField(
        "Saya telah memverifikasi robots.txt dan izin/ketentuan publikasi."
    )
    enabled = BooleanField("Aktifkan sumber setelah pemeriksaan.")
    submit = SubmitField("Simpan sumber")

    def _validate_https_url(self, value: str, field_name: str) -> None:
        try:
            parsed = urlsplit(value.strip())
            port = parsed.port
        except ValueError as error:
            raise ValidationError("URL tidak valid.") from error
        if (
            parsed.scheme.lower() != "https"
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or (port is not None and port != 443)
        ):
            raise ValidationError(
                f"{field_name} harus menggunakan URL HTTPS publik yang valid."
            )

    def validate_homepage_url(self, field) -> None:
        self._validate_https_url(field.data, "URL beranda")

    def validate_feed_url(self, field) -> None:
        self._validate_https_url(field.data, "URL feed")

    def validate_tos_url(self, field) -> None:
        if field.data:
            self._validate_https_url(field.data, "URL ketentuan")

    def validate(self, extra_validators=None) -> bool:
        if not super().validate(extra_validators):
            return False
        if self.enabled.data and not self.permission_verified.data:
            self.enabled.errors.append(
                "Sumber tidak dapat diaktifkan sebelum izin diverifikasi."
            )
            return False
        if (
            self.permission_verified.data
            and not self.tos_url.data
            and not self.license_notes.data
        ):
            self.license_notes.errors.append(
                "Catat URL ketentuan atau bukti izin sebelum verifikasi."
            )
            return False
        return True


class TakedownRequestForm(FlaskForm):
    contact_email = StringField(
        "Email kontak", validators=[DataRequired(), Length(max=254)]
    )
    item_url = StringField(
        "URL berita yang diminta untuk ditinjau",
        validators=[DataRequired(), Length(max=2048)],
    )
    reason = TextAreaField(
        "Alasan permintaan",
        validators=[DataRequired(), Length(min=10, max=2000)],
    )
    submit = SubmitField("Kirim permintaan")

    def validate_contact_email(self, field) -> None:
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", field.data.strip()):
            raise ValidationError("Masukkan alamat email yang valid.")

    def validate_item_url(self, field) -> None:
        try:
            parsed = urlsplit(field.data.strip())
        except ValueError as error:
            raise ValidationError("URL berita tidak valid.") from error
        if (
            parsed.scheme.lower() not in {"http", "https"}
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
        ):
            raise ValidationError("URL berita harus menggunakan HTTP atau HTTPS.")
