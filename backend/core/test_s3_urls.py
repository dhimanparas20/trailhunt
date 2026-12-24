"""``sign_media_url``: plain URL locally, the storage's signed URL on S3."""

from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase, override_settings

from core.s3_urls import sign_media_url


class _Field:
    def __init__(self, name="reviews/a.jpg", url="/media/reviews/a.jpg", storage=None):
        self.name = name
        self.storage = storage
        self._url = url

    def __bool__(self):
        return bool(self.name)

    @property
    def url(self):
        if isinstance(self._url, Exception):
            raise self._url
        return self._url


class SignMediaUrlTests(SimpleTestCase):
    def test_nothing_to_sign(self):
        for value in (None, _Field(name=""), _Field(name=None)):
            self.assertIsNone(sign_media_url(value))

    @override_settings(DJANGO_USE_S3=False)
    def test_local_storage_returns_the_media_url(self):
        self.assertEqual(sign_media_url(_Field()), "/media/reviews/a.jpg")
        self.assertIsNone(sign_media_url(_Field(url=ValueError("no url"))))

    @override_settings(DJANGO_USE_S3=True)
    def test_s3_asks_the_storage_for_a_signed_url(self):
        storage = mock.Mock()
        storage.url.return_value = "https://bucket.example/a.jpg?X-Amz-Signature=abc"
        signed = sign_media_url(_Field(storage=storage))
        self.assertEqual(signed, "https://bucket.example/a.jpg?X-Amz-Signature=abc")
        storage.url.assert_called_once_with("reviews/a.jpg")

    @override_settings(DJANGO_USE_S3=True)
    def test_s3_failure_gives_no_url_rather_than_an_unsigned_one(self):
        storage = mock.Mock()
        storage.url.side_effect = RuntimeError("no credentials")
        with self.assertLogs("core.s3_urls", "ERROR"):
            self.assertIsNone(sign_media_url(_Field(storage=storage)))
        self.assertIsNone(sign_media_url(_Field(storage=SimpleNamespace())))
