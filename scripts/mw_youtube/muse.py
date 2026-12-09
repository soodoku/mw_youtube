"""Preserve the failed Muse receipt when retrying a gateway error once."""

import base64
import hashlib
import json
import shutil
from copy import deepcopy
from io import BytesIO

from mw_youtube.records import save


def check_disk(folder):
    # Reserve headroom for responses and calls already in flight.
    if shutil.disk_usage(folder).free < 512 * 1024**2:
        raise OSError("Muse capture paused with less than 512 MiB free")


def compact_receipt(call):
    """Keep the exact request digest after the source image and answer are saved."""
    request = call / "request.json"
    if request.exists() and (call / "answer.json").exists():
        digest = hashlib.sha256(request.read_bytes()).hexdigest()
        save(call / "request.sha256", digest + "\n")
        request.unlink(missing_ok=True)


def compact_image(messages):
    from PIL import Image

    converted = deepcopy(messages)
    (part,) = [
        item
        for message in converted
        for item in message["content"]
        if item["type"] == "image_url"
    ]
    uri = part["image_url"]["url"]
    raw = base64.b64decode(uri.removeprefix("data:image/jpeg;base64,"), validate=True)
    with Image.open(BytesIO(raw)) as image:
        for quality in (90, 85, 80, 75, 70):
            encoded = BytesIO()
            image.save(encoded, format="JPEG", quality=quality, optimize=True)
            # Leave room for the Base64 expansion, publisher context, roster and output.
            if encoded.tell() <= 650_000:
                part["image_url"]["url"] = "data:image/jpeg;base64," + base64.b64encode(
                    encoded.getvalue()
                ).decode("ascii")
                return converted, quality
    raise ValueError("Cannot fit this image at its original resolution")


def complete(client, messages, schema, *, key_extra, **options):
    try:
        return gateway_checked(client, messages, schema, key_extra, options)
    except ValueError as exc:
        if str(exc) != "request exceeds the context limit":
            raise
    # museclient applies this bound before reserving or sending the request.
    converted, quality = compact_image(messages)
    return gateway_checked(
        client, converted, schema, {**key_extra, "jpeg_quality": quality}, options
    )


def gateway_checked(client, messages, schema, key_extra, options):
    from museclient import ResponseError

    try:
        return client.complete(messages, schema, key_extra=key_extra, **options)
    except ResponseError:
        arguments = {k: v for k, v in options.items() if k != "with_call"}
        folder = client.folder_for(messages, schema, key_extra=key_extra, **arguments)
        receipt = json.loads((folder / "response.json").read_text())
        if receipt["status"] not in (502, 503, 504):
            raise
    return client.complete(
        messages,
        schema,
        key_extra={**key_extra, "gateway_retry_of": folder.name},
        **options,
    )
