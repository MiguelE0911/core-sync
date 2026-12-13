import base64

import pytest

from remote.ps import PSResult, as_list, bootstrap_command, encode_payload, ps_int, ps_str, wrap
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


def test_bootstrap_is_short_and_constant():
    cmd = bootstrap_command()
    assert len(cmd) < 600  # muy por debajo del límite de 8191 caracteres de cmd.exe
    assert cmd == bootstrap_command()
    b64 = cmd.rsplit(" ", 1)[1]
    assert "ReadToEnd" in base64.b64decode(b64).decode("utf-16-le")


def test_payload_is_ascii_base64_of_utf8():
    script = "'ñandú ÁÉÍÓÚ ’'"
    payload = encode_payload(script)
    assert payload.isascii()
    assert base64.b64decode(payload).decode("utf-8") == script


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
