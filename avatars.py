import io

from PIL import Image, ImageOps


def normalize(data):
    if len(data) > 2 * 1024 * 1024:
        raise ValueError("La foto debe pesar hasta 2 MB.")
    try:
        with Image.open(io.BytesIO(data), formats=["GIF", "JPEG", "PNG", "WEBP"]) as photo:
            if photo.width * photo.height > 16_000_000:
                raise ValueError("La imagen supera los 16 megapíxeles.")
            if photo.format == "GIF" and getattr(photo, "is_animated", False):
                frames, durations = [], []
                for index in range(121):
                    try:
                        photo.seek(index)
                    except EOFError:
                        break
                    if index == 120 or photo.width * photo.height * (index + 1) > 32_000_000:
                        raise ValueError("Usa un GIF más corto o de menor resolución.")
                    frames.append(ImageOps.fit(photo.convert("RGBA"), (128, 128)))
                    durations.append(max(20, photo.info.get("duration", 100)))
                output = io.BytesIO()
                frames[0].save(output, format="WEBP", save_all=True, append_images=frames[1:],
                               duration=durations, loop=0, quality=80)
                return output.getvalue()
            photo = ImageOps.fit(ImageOps.exif_transpose(photo).convert("RGB"), (128, 128))
            output = io.BytesIO()
            photo.save(output, format="WEBP", quality=86)
            return output.getvalue()
    except (OSError, Image.DecompressionBombError) as exc:
        raise ValueError("Selecciona una imagen GIF, JPG, PNG o WebP válida.") from exc

