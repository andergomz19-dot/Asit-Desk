import io

from PIL import Image, ImageOps


def normalize(data):
    if len(data) > 2 * 1024 * 1024:
        raise ValueError("La foto debe pesar hasta 2 MB.")
    try:
        with Image.open(io.BytesIO(data), formats=["JPEG", "PNG", "WEBP"]) as photo:
            if photo.width * photo.height > 16_000_000:
                raise ValueError("La imagen supera los 16 megapíxeles.")
            photo = ImageOps.fit(ImageOps.exif_transpose(photo).convert("RGB"), (128, 128))
            output = io.BytesIO()
            photo.save(output, format="WEBP", quality=86)
            return output.getvalue()
    except (OSError, Image.DecompressionBombError) as exc:
        raise ValueError("Selecciona una imagen JPG, PNG o WebP válida.") from exc
