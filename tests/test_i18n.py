import pytest

from lan_mic_suppressor import i18n
from lan_mic_suppressor.audio_engine import AudioDeviceError
from lan_mic_suppressor.calibration import CalibrationResult


@pytest.fixture(autouse=True)
def english():
    i18n.set_language("en")
    yield
    i18n.set_language("en")


def test_every_key_exists_in_every_language():
    en, vi = set(i18n.STRINGS["en"]), set(i18n.STRINGS["vi"])
    assert en - vi == set(), "missing in Vietnamese"
    assert vi - en == set(), "missing in English"


@pytest.mark.parametrize("key", sorted(i18n.STRINGS["en"]))
def test_placeholders_match_between_languages(key):
    assert i18n.placeholders(i18n.STRINGS["vi"][key]) == i18n.placeholders(i18n.STRINGS["en"][key])


def test_t_follows_the_current_language():
    assert i18n.t("engine.start") == "Start Engine"
    i18n.set_language("vi")
    assert i18n.t("engine.start") == "Bắt đầu"
    assert i18n.t("form.port_invalid", field="Cổng") == "Cổng phải là số từ 1 đến 65535."


def test_unknown_language_and_missing_key_fall_back():
    i18n.set_language("fr")
    assert i18n.get_language() == "en"
    assert i18n.t("no.such.key") == "no.such.key"


def test_language_detection():
    assert i18n.language_for_langid(0x042A) == "vi"  # vi-VN
    assert i18n.language_for_langid(0x0409) == "en"  # en-US
    assert i18n.resolve("vi") == "vi" and i18n.resolve("en") == "en"
    assert i18n.resolve("auto") in ("vi", "en")


def test_variants_cover_both_languages():
    assert i18n.variants("device.none") == {"(no devices)", "(không có thiết bị)"}


def test_core_errors_carry_codes_and_english_text():
    error = AudioDeviceError("audio.output_not_found", name="X")
    assert error.code == "audio.output_not_found" and error.params == {"name": "X"}
    assert "not found" in str(error)
    result = CalibrationResult(True, "calib.ok", {"offset": "18.0"}, bleed_offset_db=18.0)
    assert result.message == "Bleed Offset set to 18.0 dB."
    i18n.set_language("vi")
    assert i18n.t(result.code, **result.params) == "Đã đặt Độ chênh tiếng lọt là 18.0 dB."
