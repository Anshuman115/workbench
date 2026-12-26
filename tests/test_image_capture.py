import io
import struct
import zlib

import pytest
from PIL import Image

from tests.test_library import auth_client


@pytest.mark.parametrize('format,filename', [('PNG', 'Screenshot 2026-10-25 at 8.15.00\u202fPM.png'), ('JPEG', 'screen.jpg'), ('WEBP', 'screen.webp'), ('TIFF', 'Screen Shot.tiff'), ('BMP', 'screen.bmp'), ('GIF', 'screen.gif'), ('AVIF', 'screen.avif')])
def test_raster_screenshots_are_decoded_from_bytes_not_names_or_mime(tmp_path, format, filename):
    _, client, headers = auth_client(tmp_path)
    payload = io.BytesIO()
    Image.new('RGB', (48, 32), (84, 87, 94)).save(payload, format=format)
    payload.seek(0)
    saved = client.post('/api/assets', data={'file': (payload, filename, 'application/octet-stream')}, headers=headers)
    assert saved.status_code == 201, saved.json
    assert (saved.json['width'], saved.json['height']) == (48, 32)
    with Image.open(io.BytesIO(client.get(saved.json['url']).data)) as image:
        assert image.format == 'WEBP'


def test_heic_can_be_uploaded_without_conversion(tmp_path):
    import pillow_heif
    payload = io.BytesIO()
    pillow_heif.from_pillow(Image.new('RGB', (48, 32), (80, 85, 90))).save(payload)
    payload.seek(0)
    _, client, headers = auth_client(tmp_path)
    saved = client.post('/api/assets', data={'file': (payload, 'Screenshot.HEIC', 'application/octet-stream')}, headers=headers)
    assert saved.status_code == 201, saved.json
    assert saved.json['width'] == 48


def test_high_resolution_screenshot_over_old_pixel_limit_is_supported(tmp_path):
    _, client, headers = auth_client(tmp_path)
    payload = io.BytesIO()
    Image.new('RGB', (6000, 3500), (17, 18, 20)).save(payload, format='PNG')
    payload.seek(0)
    saved = client.post('/api/assets', data={'file': (payload, 'Screen Shot.png')}, headers=headers)
    assert saved.status_code == 201, saved.json
    assert saved.json['width'] == 6000 and saved.json['height'] == 3500


def test_untrusted_uploads_still_enforce_byte_pixel_and_format_limits(tmp_path):
    _, client, headers = auth_client(tmp_path)
    for payload in [b'<svg onload="alert(1)"></svg>', b'%PDF-1.7 fake', b'not an image', b'x' * (25 * 1024 * 1024 + 1)]:
        result = client.post('/api/assets', data={'file': (io.BytesIO(payload), 'Screenshot.png', 'image/png')}, headers=headers)
        assert result.status_code == 400
    png = io.BytesIO()
    Image.new('RGB', (2, 2)).save(png, format='PNG')
    payload = bytearray(png.getvalue())
    payload[16:24] = struct.pack('>II', 7000, 6000)
    payload[29:33] = struct.pack('>I', zlib.crc32(payload[12:29]))
    result = client.post('/api/assets', data={'file': (io.BytesIO(payload), 'oversized.png')}, headers=headers)
    assert result.status_code == 400
