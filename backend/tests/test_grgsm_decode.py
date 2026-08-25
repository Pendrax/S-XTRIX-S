"""Module grgsm_decode — ligne de commande, validations et garde-fous.

`grgsm_decode` n'est pas installé dans le pod cloud : ce qui est vérifié ici est
la logique qui l'entoure (construction exacte de la commande pour chaque mode,
analyse de la clé Kc, classification des fichiers, refus des chemins hors
`captures/`). Le décodage réel se valide en local avec gr-gsm.
"""
import os

import pytest

import grgsm_decode as gd

PREFIX = ["/usr/bin/grgsm_decode"]


# ---------------- Kc ----------------
def test_parse_kc_both_formats():
    assert gd.parse_kc("1234567890ABCDEF") == [0x12, 0x34, 0x56, 0x78, 0x90, 0xAB, 0xCD, 0xEF]
    assert gd.parse_kc("0x12,0x34,0x56,0x78,0x90,0xAB,0xCD,0xEF") == \
        [0x12, 0x34, 0x56, 0x78, 0x90, 0xAB, 0xCD, 0xEF]
    assert gd.parse_kc("0x1234567890ABCDEF")[0] == 0x12
    assert gd.parse_kc("") == []
    assert gd.parse_kc(None) == []


@pytest.mark.parametrize("bad", ["12345", "1234567890ABCDE", "0x12,0x34", "GGGGGGGGGGGGGGGG",
                                 "0x12,0x34,0x56,0x78,0x90,0xAB,0xCD,0xZZ"])
def test_parse_kc_rejects_garbage(bad):
    with pytest.raises(ValueError):
        gd.parse_kc(bad)


def test_kc_to_arg_format():
    assert gd.kc_to_arg([0x12, 0x34, 0, 255, 1, 2, 3, 4]) == \
        "0x12,0x34,0x00,0xFF,0x01,0x02,0x03,0x04"


# ---------------- command line ----------------
def test_argv_bcch_cfile_minimal():
    cmd = gd.build_argv(PREFIX, kind="cfile", path="/app/captures/x.cfile", mode="BCCH",
                        timeslot=0, arfcn=44, samp_rate=1000000)
    assert cmd == PREFIX + ["-c", "/app/captures/x.cfile", "-s", "1000000", "-a", "44",
                            "-m", "BCCH", "-t", "0", "-v"]


def test_argv_frequency_instead_of_arfcn_and_ppm():
    cmd = gd.build_argv(PREFIX, kind="cfile", path="x.cfile", mode="BCCH", timeslot=0,
                        freq_mhz=943.8, ppm=12, samp_rate=2000000, verbose=False)
    assert "-f" in cmd and cmd[cmd.index("-f") + 1] == "943.8M"
    assert cmd[cmd.index("--ppm") + 1] == "12"
    assert "-a" not in cmd and "-v" not in cmd


def test_argv_burst_file_has_no_sample_rate():
    cmd = gd.build_argv(PREFIX, kind="bursts", path="/app/captures/c.bursts", mode="SDCCH8",
                        timeslot=1, subslot=3)
    assert cmd[1:3] == ["-b", "/app/captures/c.bursts"]
    assert "-s" not in cmd and "-a" not in cmd
    assert cmd[cmd.index("-u") + 1] == "3"


def test_argv_subslot_ignored_on_bcch():
    cmd = gd.build_argv(PREFIX, kind="cfile", path="x", mode="BCCH", timeslot=0, subslot=2)
    assert "-u" not in cmd


def test_argv_decryption_only_when_kc_present():
    kc = gd.parse_kc("1234567890ABCDEF")
    cmd = gd.build_argv(PREFIX, kind="cfile", path="x", mode="SDCCH8", timeslot=1, a5=3, kc=kc)
    assert cmd[cmd.index("-e") + 1] == "3"
    assert cmd[cmd.index("-k") + 1] == "0x12,0x34,0x56,0x78,0x90,0xAB,0xCD,0xEF"
    assert "-e" not in gd.build_argv(PREFIX, kind="cfile", path="x", mode="SDCCH8",
                                     timeslot=1, a5=3, kc=[])


def test_argv_tch_full_options():
    cmd = gd.build_argv(PREFIX, kind="cfile", path="x", mode="TCHH", timeslot=2,
                        codec="AMR12.2", speech_out="/tmp/s.amr", sub_channel=1,
                        multi_rate="28111a40", voice_boundary=True, print_bursts=True)
    assert cmd[cmd.index("-d") + 1] == "AMR12.2"
    assert cmd[cmd.index("-o") + 1] == "/tmp/s.amr"
    assert cmd[cmd.index("--sub-channel") + 1] == "1"
    assert cmd[cmd.index("--multi-rate") + 1] == "28111a40"
    assert "--voice-boundary" in cmd and "-p" in cmd


def test_argv_tch_options_absent_on_control_channel():
    cmd = gd.build_argv(PREFIX, kind="cfile", path="x", mode="BCCH", timeslot=0,
                        codec="FR", speech_out="/tmp/s", voice_boundary=True)
    for flag in ("-d", "-o", "--sub-channel", "--multi-rate", "--voice-boundary"):
        assert flag not in cmd


# ---------------- validation ----------------
def test_validate_returns_sorted_unique_timeslots():
    assert gd.validate(mode="BCCH", timeslots=[2, 0, 2, 1], subslot=None, a5=1,
                       codec="FR", multi_rate=None, sub_channel=0) == [0, 1, 2]


@pytest.mark.parametrize("kw,msg", [
    ({"mode": "NOPE"}, "Mode invalide"),
    ({"timeslots": []}, "Aucun timeslot"),
    ({"timeslots": [8]}, "Timeslot invalide"),
    ({"timeslots": [-1]}, "Timeslot invalide"),
    ({"subslot": 9}, "Sous-slot invalide"),
    ({"a5": 4}, "Version A5"),
    ({"a5": 0}, "Version A5"),
    ({"mode": "TCHF", "codec": "OPUS"}, "Codec invalide"),
    ({"mode": "TCHH", "sub_channel": 2}, "Sous-canal"),
    ({"mode": "TCHF", "multi_rate": "zz11"}, "MultiRate invalide"),
])
def test_validate_rejects(kw, msg):
    base = {"mode": "BCCH", "timeslots": [0], "subslot": None, "a5": 1,
            "codec": "FR", "multi_rate": None, "sub_channel": 0}
    with pytest.raises(ValueError) as e:
        gd.validate(**{**base, **kw})
    assert msg in str(e.value)


# ---------------- files ----------------
def test_classify_extensions():
    assert gd.classify("a.cfile") == "cfile" and gd.classify("a.CF32") == "cfile"
    assert gd.classify("a.bursts") == "bursts"
    assert gd.classify("a.bin") == "raw" and gd.classify("a.iq") == "raw"
    assert gd.classify("a.txt") == "unknown"


def test_safe_name_blocks_traversal():
    assert gd.safe_name("../../etc/passwd") == "passwd"
    assert gd.safe_name("my file (1).cfile") == "my_file__1_.cfile"
    for bad in ("", "   ", "..", "/"):
        with pytest.raises(ValueError):
            gd.safe_name(bad)


def test_resolve_input_only_inside_capture_dirs(tmp_path):
    gd.CAPTURE_DIR.mkdir(parents=True, exist_ok=True)
    good = gd.CAPTURE_DIR / "unit_test_probe.cfile"
    good.write_bytes(b"\x00" * 16)
    outside = tmp_path / "evil.cfile"
    outside.write_bytes(b"\x00" * 16)
    try:
        assert gd.resolve_input("unit_test_probe.cfile") == good.resolve()
        assert gd.resolve_input(str(good)) == good.resolve()
        names = [f["name"] for f in gd.list_inputs()]
        assert "unit_test_probe.cfile" in names
        for bad in (str(outside), "/etc/passwd", "../../etc/passwd", ""):
            with pytest.raises(ValueError):
                gd.resolve_input(bad)
    finally:
        os.remove(good)


def test_iq_conversion_is_real_math(tmp_path):
    """uint8 I/Q → complex64 : 127/128 doit donner ~0, 255 → ~+1, 0 → ~-1."""
    import numpy as np

    src = tmp_path / "iq.bin"
    dst = tmp_path / "iq.cfile"
    src.write_bytes(bytes([255, 128, 0, 128, 128, 255]))
    n = gd.convert_iq_u8_to_cfile(str(src), str(dst))
    assert n == 3
    c = np.fromfile(dst, dtype=np.complex64)
    assert abs(c[0].real - 1.0) < 0.01 and abs(c[0].imag) < 0.01
    assert abs(c[1].real + 1.0) < 0.01
    assert abs(c[2].imag - 1.0) < 0.01
