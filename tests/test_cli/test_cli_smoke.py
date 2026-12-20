from __future__ import annotations

from unforgotten.cli.app import main


def test_cli_version(capsys):
    # argparse version action exits via SystemExit
    try:
        main(["--version"])
    except SystemExit as exc:
        assert exc.code == 0
    out = capsys.readouterr().out
    assert "unforgotten" in out


def test_cli_platforms_list(capsys):
    code = main(["--no-color", "platforms", "list"])
    out = capsys.readouterr().out
    assert code == 0
    assert "github" in out.lower()
    assert "Total:" in out


def test_cli_config_show(capsys):
    code = main(["--no-color", "config", "show"])
    out = capsys.readouterr().out
    assert code == 0
    assert "scan:" in out


def test_cli_platforms_categories(capsys):
    code = main(["--no-color", "platforms", "categories"])
    out = capsys.readouterr().out
    assert code == 0
    assert "development" in out.lower()
    assert "Total:" in out
