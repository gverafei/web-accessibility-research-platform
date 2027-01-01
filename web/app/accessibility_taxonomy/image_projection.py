"""Keep verified originals and bound oversized raster evidence for vision judges."""
import base64
import hashlib
import io
import math
import struct
import threading
import zlib
from PIL import Image, ImageFile, ImageOps, UnidentifiedImageError
from harness.contracts import ContractError

VERSION = 'verified-raster-projection-v1'
MAX_NATIVE_PATCHES = 30000
PROJECTED_LONG_EDGE = 2048
# A CDN may negotiate another format than its Content-Type says
# (coursera.org: AVIF bytes labelled image/png); the provider answered HTTP 502 to the
# mislabelled data URL, every time. The decoded format decides the label, and a format
# the vision judges do not accept is transcoded to PNG.
ACCEPTED_FORMATS = {'PNG': 'image/png', 'JPEG': 'image/jpeg', 'WEBP': 'image/webp'}


PARTIAL = threading.Lock()


def decoded(body):
    """The image with its pixels read, and whether its file was complete. A browser draws the part of a
    cut file that it can read (one site serves one); the provider rejects the file."""
    image = Image.open(io.BytesIO(body))
    try:
        image.load()
        return image, True
    except (OSError, SyntaxError):
        with PARTIAL:
            previous, ImageFile.LOAD_TRUNCATED_IMAGES = ImageFile.LOAD_TRUNCATED_IMAGES, True
            try:
                image = Image.open(io.BytesIO(body))
                image.load()
            finally:
                ImageFile.LOAD_TRUNCATED_IMAGES = previous
        return image, False


def without_damaged_metadata(body):
    """A PNG without the ancillary chunks whose checksum is wrong, which a browser also ignores
    (one site: a logo with a damaged colour profile). The pixels are not touched."""
    signature = b'\x89PNG\r\n\x1a\n'
    if not body.startswith(signature):
        return body
    kept, position = [signature], len(signature)
    while position + 12 <= len(body):
        end = position + 12 + struct.unpack('>I', body[position:position + 4])[0]
        chunk = body[position:end]
        ancillary = bool(chunk[4] & 0x20)
        if not ancillary or zlib.crc32(chunk[4:-4]) == struct.unpack('>I', chunk[-4:])[0]:
            kept.append(chunk)
        position = end
    return b''.join(kept)


def image_part(body, mime):
    """Retain accepted images byte-for-byte; never crop an oversized original."""
    source_sha256 = hashlib.sha256(body).hexdigest()
    try:
        try:
            image, intact = decoded(body)
        except UnidentifiedImageError:
            image, intact = decoded(without_damaged_metadata(body))[0], False
    except (OSError, SyntaxError, UnidentifiedImageError, Image.DecompressionBombError) as error:
        raise ContractError('Verified raster evidence cannot be decoded') from error
    with image:
        original_size = image.size
        decoded_mime = ACCEPTED_FORMATS.get(image.format)
        if decoded_mime:
            mime = decoded_mime
        patches = math.ceil(image.width / 32) * math.ceil(image.height / 32)
        projection = None
        if patches > MAX_NATIVE_PATCHES or not decoded_mime or not intact:
            projected = ImageOps.exif_transpose(image)
            if patches > MAX_NATIVE_PATCHES:
                projected.thumbnail((PROJECTED_LONG_EDGE, PROJECTED_LONG_EDGE), Image.Resampling.LANCZOS)
            if projected.mode not in ('RGB', 'RGBA', 'L', 'LA', 'P'):
                projected = projected.convert('RGBA' if 'A' in projected.getbands() else 'RGB')
            output = io.BytesIO()
            projected.save(output, format='PNG')
            projected_body = output.getvalue()
            projection = {
                'version': VERSION,
                'source_sha256': source_sha256,
                'source_dimensions': list(original_size),
                'source_mime': mime,
                'source_format': image.format,
                'projected_sha256': hashlib.sha256(projected_body).hexdigest(),
                'projected_dimensions': list(projected.size),
                'projected_mime': 'image/png',
                'policy': 'Complete image, aspect ratio preserved, no crop or upscaling; original verified bytes retained.',
            }
            body, mime = projected_body, 'image/png'
    part = {'type': 'image_url', 'image_url': {
        'url': 'data:' + mime + ';base64,' + base64.b64encode(body).decode()}}
    return part, projection
