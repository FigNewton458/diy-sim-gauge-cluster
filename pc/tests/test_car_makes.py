"""Car name -> make -> OLED logo."""

import json
from pathlib import Path

import pytest

import forza_fh6
from car_makes import LOGO_DIR, CarLogos, is_known, load_logo_lines, make_for, read_pbm
from car_names import LIST_PATH
from protocol import MAX_LOGO_PX, NO_LOGO_LINE, logo_bytes, logo_line

ART = sorted(LOGO_DIR.glob("*.pbm"))


def listed_names():
    return list(json.loads(LIST_PATH.read_text(encoding="utf-8"))["names"].values())


@pytest.mark.skipif(not LIST_PATH.exists(), reason="the car list is left out of the public version")
def test_every_listed_car_has_a_maker_or_is_listed_as_having_none():
    missing = [n for n in listed_names() if not is_known(n)]
    assert missing == []


@pytest.mark.parametrize("name,slug", [
    ("2020 Ford GT", "ford"),
    ("1965 Ford Mustang", "mustang"),
    ("2015 Formula Drift #13 Ford Mustang", "mustang"),
    ("2018 DeBerti Ford Mustang GT", "mustang"),
    ("2016 Ford Shelby GT350R", "shelby"),
    ("1965 Shelby Cobra 427", "shelby"),
    ("2023 Chevrolet Corvette Z06", "corvette"),
    ("2013 Formula Drift #777 Chevrolet Corvette", "corvette"),
    ("1969 Chevrolet Camaro", "chevrolet"),
    ("1999 Dodge Viper GTS ACR", "viper"),
    ("2013 Viper GTS", "viper"),
    ("2018 Dodge Challenger", "dodge"),
    ("2023 BMW M2", "bmw_m"),
    ("2008 BMW Z4 M Coupe", "bmw_m"),
    ("2020 Formula Drift #91 BMW M2", "bmw_m"),
    ("1989 Formula Drift #98 BMW 325I", "bmw"),
    ("2009 Mercedes-Benz SL 65 AMG", "amg"),
    ("2021 Merceds-AMG One", "amg"),
    ("1954 Mercedes-Benz 300 SL", "mercedes"),
    ("2005 Mazdaspeed Roadster", "mazda"),
    ("2026 GR GT Prototype", "gr"),
    ("2021 Toyota GR Yaris", "gr"),
    ("2016 Toyota Supra", "toyota"),
    ("2020 Formula Drift #151 Toyota GR Supra", "gr"),
    ("2023 Formula Drift #64 Forsberg Racing Nissan Z", "nissan"),
    ("1995 Nisan 240SX", "nissan"),
    ("2018 Formula Drift #117 599 GTB Fiorano", "ferrari"),
    ("2016 Formula Drift #530 HSV Maloo Gen-F", "holden"),
    ("2014 Holden HSV GTS", "holden"),
    ("1965 Mini Cooper S", "mini"),
    ("2013 MINI JCW GP", "mini"),
    ("2022 Wuling Mini EV", "wuling"),
    ("2019 Casey Currie Motorsports #4402 Ultra 4 Trophy Jeep", "jeep"),
    ("2013 Deberti Wrangler Unlimited", "jeep"),
    ("2019 Deberti Toyota Tacoma TRD The Performance Truck", "toyota"),
    ("2015 Land Rover Defender", "land_rover"),
    ("2022 Hyundai N Vision 74", "hyundai"),
    ("2022 Cadillac CT5-V Blackwing", "cadillac"),
    ("Aston Martin Vantage", "aston_martin"),  # typed on the phone, no year
])
def test_make_for(name, slug):
    assert make_for(name) == slug


@pytest.mark.parametrize("name", ["2554 AMG Transport Dynamics M12 Warthog FAV", "2014 Bus (Traffic)", "NUL_CAR_00",
                                  "2018 Flatbed Truck (Traffic)", "2014 Box Truck (Traffic)"])
def test_no_maker_on_purpose(name):
    assert make_for(name) is None and is_known(name)


def test_an_unknown_new_car_is_not_known():
    assert make_for("2030 Zorblatt X9") is None and not is_known("2030 Zorblatt X9")


@pytest.mark.skipif(not ART, reason="config/logos/ is left out of the public version")
@pytest.mark.parametrize("path", ART, ids=lambda p: p.stem)
def test_every_pbm_parses_fits_and_round_trips(path):
    w, h, rows = read_pbm(path)
    assert w <= MAX_LOGO_PX and h <= MAX_LOGO_PX
    data = logo_bytes(rows)
    line = logo_line(w, h, data)
    assert line == f"B,{w},{h},{data.hex()}\n"
    assert len(line) - 1 <= 639  # LineParser::kMaxLine - 1
    # Unpacks back to the art: MSB-left, rows padded to whole bytes.
    stride = (w + 7) // 8
    for y, row in enumerate(rows):
        unpacked = "".join(f"{b:08b}" for b in data[y * stride:(y + 1) * stride])
        assert unpacked[:w] == row and set(unpacked[w:]) <= {"0"}


@pytest.mark.skipif(not ART, reason="config/logos/ is left out of the public version")
def test_each_approved_slug_is_reachable_from_the_list():
    reachable = {make_for(n) for n in listed_names()} | {forza_fh6.GAME[0]}  # the game's own mark is the fallback
    assert {p.stem for p in ART} <= reachable


def test_logo_bytes_pads_rows_to_whole_bytes():
    assert logo_bytes(["101", "010"]) == bytes([0b10100000, 0b01000000])
    assert logo_bytes(["111111111"]) == bytes([0xFF, 0x80])


@pytest.mark.parametrize("w,h,n", [(0, 1, 0), (45, 1, 6), (1, 45, 45), (8, 2, 1)])
def test_logo_line_rejects_what_the_firmware_would(w, h, n):
    with pytest.raises(ValueError):
        logo_line(w, h, bytes(n))


def _write(folder: Path, name: str, text: str) -> None:
    (folder / name).write_text(text, encoding="ascii")


def test_missing_or_empty_folder_means_no_logos(tmp_path):
    assert load_logo_lines(tmp_path / "nope") == {}
    assert CarLogos(lambda _: "2020 Ford GT", tmp_path / "nope").line(5) == NO_LOGO_LINE
    assert CarLogos(lambda _: "2020 Ford GT", tmp_path).line(5) == NO_LOGO_LINE


def test_bad_art_is_skipped_not_fatal(tmp_path, capsys):
    _write(tmp_path, "ford.pbm", "P1\n2 1\n1\n")     # short
    _write(tmp_path, "audi.pbm", "P1\n45 1\n" + "1" * 45 + "\n")  # too wide
    _write(tmp_path, "bmw.pbm", "P2\n1 1\n1\n")      # wrong magic
    _write(tmp_path, "honda.pbm", "P1\n1 1\n1\n")
    assert set(load_logo_lines(tmp_path)) == {"honda"}
    assert "ignoring ford.pbm" in capsys.readouterr().out


def test_fallback_covers_every_car_without_its_own_logo(tmp_path):
    _write(tmp_path, "ford.pbm", "P1\n8 1\n10000001\n")
    _write(tmp_path, "fh6.pbm", "P1\n8 1\n11111111\n")
    names = {1: "2020 Ford GT", 2: "2020 Bentley Continental", 3: "2014 Bus (Traffic)", 4: "2030 Zorblatt X9"}
    logos = CarLogos(names.get, tmp_path, fallback="fh6")
    assert logos.line(1) == "B,8,1,81\n"
    for car in (2, 3, 4, 99):  # no art, no maker, unknown name, not in the list at all
        assert logos.line(car) == "B,8,1,ff\n"


def test_fallback_without_art_means_no_logo(tmp_path):
    assert CarLogos(lambda _: None, tmp_path, fallback="fh6").line(1) == NO_LOGO_LINE


def test_pbm_comments_from_gimp_are_skipped(tmp_path):
    _write(tmp_path, "ford.pbm", "P1\n# Created by GIMP\n8 1\n10000001 # trailing\n")
    assert load_logo_lines(tmp_path) == {"ford": "B,8,1,81\n"}


def test_car_logos_follows_the_name(tmp_path):
    _write(tmp_path, "ford.pbm", "P1\n8 1\n10000001\n")
    names = {1: "2020 Ford GT", 2: "2020 Bentley Continental", 3: None}
    logos = CarLogos(names.get, tmp_path)
    assert logos.line(1) == "B,8,1,81\n"
    assert logos.line(2) == NO_LOGO_LINE  # a make without art
    assert logos.line(3) == NO_LOGO_LINE  # no name
    assert logos.line(99) == NO_LOGO_LINE
    names[3] = "Ford Bronco"              # typed on the phone: takes effect at once
    assert logos.line(3) == "B,8,1,81\n"
