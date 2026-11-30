from PIL import Image

from lan_mic_suppressor.icon import ICO_SIZES, make_icon_image, write_ico


def test_icon_sizes_and_transparent_corners():
    for size in (16, 32, 64, 256):
        image = make_icon_image(size)
        assert image.size == (size, size)
        assert image.mode == "RGBA"
        assert image.getpixel((0, 0))[3] < 16  # rounded tile leaves the corner clear (bar resampling haze)
        assert image.getpixel((size // 2, size // 2))[3] == 255


def test_write_ico_contains_every_size(tmp_path):
    path = write_ico(tmp_path / "app.ico")
    with Image.open(path) as ico:
        assert set(ico.info["sizes"]) == {(n, n) for n in ICO_SIZES}
