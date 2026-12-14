import base64

import pytest

from remote.ps import PSResult, as_list, ps_int, ps_str, script_bytes, script_command, wrap
from remote.ssh_backend import decode_stderr

TRICKY = ["simple", "con 'comilla'", "tipográfica ’ ‘", "$(Remove-Item C:\\)", "; Stop-Computer", "`n backtick",
          "ñandú ÁÉÍÓÚ", "C:\\Ruta con espacios\\a b.txt", 'doble "comilla"']


def test_ps_str_escapes_quotes():
    assert ps_str("a'b") == "'a''b'"
    assert ps_str("x\u2019y") == "'x\u2019\u2019y'"


def test_ps_str_rejects_nul():
    with pytest.raises(ValueError):
        ps_str("a\x00b")


def test_ps_int_rejects_non_int():
    with pytest.raises(TypeError):
        ps_int("1; Stop-Computer")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        ps_int(True)


def test_command_is_short_and_independent_of_script_size():
    cmd = script_command(r"C:\ProgramData\CoreSync\run\cs_0123456789abcdef0123456789abcdef.ps1")
    assert len(cmd) < 300 and cmd.endswith('.ps1"') and "-File" in cmd  # lejos de los 8191 de cmd.exe


def test_script_bytes_has_bom_crlf_and_utf8():
    raw = script_bytes("'ñandú'\n'x'")
    assert raw.startswith(b"\xef\xbb\xbf") and b"\r\n" in raw
    assert raw[3:].decode("utf-8") == "'ñandú'\r\n'x'"


def test_decode_stderr_falls_back_to_oem():
    assert decode_stderr("La línea de comandos es demasiado larga.".encode("cp850")) == \
        "La línea de comandos es demasiado larga."
    assert decode_stderr("ñ".encode("utf-8")) == "ñ"


def test_parse_success_and_error():
    ok = PSResult.parse("x", 0, '{"ok":true,"data":[1,2]}\r\n', "", 0.1)
    assert ok.ok and ok.data == [1, 2]
    err = PSResult.parse("x", 1, '{"ok":false,"error":"No existe"}', "", 0.1)
    assert not err.ok and err.error == "No existe"
    junk = PSResult.parse("x", 1, "", "#< CLIXML\nAcceso denegado", 0.1)
    assert not junk.ok and "Acceso denegado" in junk.error


def test_as_list():
    assert as_list(None) == [] and as_list({"a": 1}) == [{"a": 1}] and as_list([1]) == [1]


# --- Ejecución real con PowerShell local -------------------------------------
@pytest.mark.parametrize("value", TRICKY)
def test_literal_roundtrip_in_real_powershell(local_ps, value):
    """El valor llega intacto: nada se interpreta como código."""
    res = local_ps.run_ps(f"{ps_str(value)}")
    assert res.ok, res.error
    assert res.data == value


def test_errors_are_reported_as_json(local_ps):
    res = local_ps.run_ps("Get-Item -LiteralPath 'C:\\no\\existe\\zzz'")
    assert not res.ok
    assert res.exit_code == 1
    assert res.error


def test_script_larger_than_cmd_limit_runs(local_ps):
    """Un script de decenas de miles de caracteres (antes: 'línea de comandos demasiado larga')."""
    filler = "\n".join(f"$x{i} = 'relleno número {i}'" for i in range(1500))
    assert len(filler) > 40_000
    res = local_ps.run_ps(filler + "\n'ñandú'")
    assert res.ok, res.error
    assert res.data == "ñandú"
