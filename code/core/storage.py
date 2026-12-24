from django.core.files.storage import FileSystemStorage
from django.conf import settings
from pathlib import Path


class PrivatePaymentProofStorage(FileSystemStorage):

    def __init__(self, *args, **kwargs):
        private_location = Path(settings.BASE_DIR) / "private_media"

        super().__init__(
            location=private_location,
            base_url=None,
            *args,
            **kwargs
        )

    def url(self, name):
        raise ValueError(
            "Bukti pembayaran hanya dapat diakses melalui endpoint terautentikasi."
        )

class PrivateModuleAttachmentStorage(FileSystemStorage):

    def __init__(self, *args, **kwargs):
        private_location = Path(settings.BASE_DIR) / "private_media"

        super().__init__(
            location=private_location,
            base_url=None,
            *args,
            **kwargs
        )

    def url(self, name):
        raise ValueError(
            "Lampiran modul hanya dapat diakses melalui endpoint terautentikasi."
        )