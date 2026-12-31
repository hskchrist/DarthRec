"""Genera el icono del programa (se usa solo al compilar)."""
from PIL import Image, ImageDraw


def crear(ruta="darthrec.ico"):
    tam = 256
    img = Image.new("RGBA", (tam, tam), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, tam - 1, tam - 1], radius=56, fill=(14, 14, 17, 255))
    d.ellipse([74, 74, 182, 182], fill=(225, 29, 46, 255))
    d.ellipse([54, 54, 202, 202], outline=(225, 29, 46, 140), width=6)
    img.save(ruta, sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    return ruta


if __name__ == "__main__":
    print(crear())
