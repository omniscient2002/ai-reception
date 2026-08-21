import pytest

from receptionist.adapters.messaging.ses import SESEmailAdapter
from receptionist.adapters.storage.s3 import S3StorageAdapter
from receptionist.ports.canonical import EmailMessage, ObjectKey


class FakeS3Client:
    def __init__(self) -> None:
        self.puts: list[dict] = []
        self.deletes: list[dict] = []
        self.prefixes: list[str] = []

    def put_object(self, **kwargs: object) -> None:
        self.puts.append(dict(kwargs))

    def generate_presigned_url(self, method: str, Params: dict, ExpiresIn: int) -> str:
        return f"https://signed/{Params['Bucket']}/{Params['Key']}?ttl={ExpiresIn}"

    def get_paginator(self, name: str) -> "FakeS3Client":
        return self

    def paginate(self, Bucket: str, Prefix: str) -> list[dict]:
        self.prefixes.append((Bucket, Prefix))
        return [{"Contents": [{"Key": f"{Prefix}recording.mp3"}]}]

    def delete_objects(self, **kwargs: object) -> None:
        self.deletes.append(dict(kwargs))


class FakeSESClient:
    def __init__(self) -> None:
        self.sent: list[dict] = []

    def send_email(self, **kwargs: object) -> dict:
        self.sent.append(dict(kwargs))
        return {"MessageId": "msg-1"}


@pytest.mark.asyncio
async def test_s3_put_uses_kms_by_default():
    client = FakeS3Client()
    adapter = S3StorageAdapter(region="ap-south-1", bucket="recs", client=client)
    await adapter.put(ObjectKey("recs", "tenants/1/a.mp3"), b"data")
    assert client.puts[0]["ServerSideEncryption"] == "aws:kms"
    assert client.puts[0]["Key"] == "tenants/1/a.mp3"


@pytest.mark.asyncio
async def test_s3_signed_url_and_delete_prefix():
    client = FakeS3Client()
    adapter = S3StorageAdapter(region="ap-south-1", bucket="recs", client=client)
    url = await adapter.signed_url(ObjectKey("recs", "tenants/1/a.mp3"), 300)
    assert "tenants/1/a.mp3" in url
    await adapter.delete_prefix("recs", "tenants/1/")
    assert client.deletes[0]["Delete"]["Objects"] == [{"Key": "tenants/1/recording.mp3"}]


@pytest.mark.asyncio
async def test_ses_send_returns_message_id():
    client = FakeSESClient()
    adapter = SESEmailAdapter(region="ap-south-1", from_email="noreply@x.in", client=client)
    message_id = await adapter.send(EmailMessage(to="a@b.com", subject="Hi", body_text="Hello"))
    assert message_id == "msg-1"
    sent = client.sent[0]
    assert sent["Destination"]["ToAddresses"] == ["a@b.com"]
