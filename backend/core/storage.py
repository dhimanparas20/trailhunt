"""S3 storage for uploads. The content type comes from the file's extension.

The library would store whatever type the client sent, so a file could be served
as a web page from the media domain.
"""

from pathlib import PurePosixPath

from storages.backends.s3 import S3Storage

IMAGE_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".gif": "image/gif",
}
CONTENT_TYPES = {
    **IMAGE_TYPES,
    ".mp4": "video/mp4",
    ".m4v": "video/mp4",
    ".mov": "video/quicktime",
    ".webm": "video/webm",
    ".pdf": "application/pdf",
    ".md": "text/plain; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
}


class MediaStorage(S3Storage):
    def get_object_parameters(self, name):
        params = super().get_object_parameters(name)
        extension = PurePosixPath(name).suffix.lower()
        params["ContentType"] = CONTENT_TYPES.get(extension, "application/octet-stream")
        if extension not in CONTENT_TYPES:
            params["ContentDisposition"] = "attachment"
        if extension in IMAGE_TYPES:  # a replaced image always gets a new name
            params["CacheControl"] = "public, max-age=31536000, immutable"
        return params
