import importlib.util
import os

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("h0_service", os.path.join(SCRIPTS, "h0-service.py"))
svc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(svc)


def _settings(text):
    return dict(line.split("=", 1) for line in text.splitlines() if "=" in line and not line.startswith("#"))


def test_systemd_unit_never_gives_up_and_backs_off():
    s = _settings(svc.systemd_unit())
    assert s["StartLimitIntervalSec"] == "0"
    assert "StartLimitBurst" not in s
    assert s["Restart"] == "on-failure"
    assert int(s["RestartSteps"]) > 0
    assert int(s["RestartMaxDelaySec"]) > int(s["RestartSec"])


def test_without_a_service_manager_linux_options_fit_the_situation():
    plain = svc.no_service_help(wsl=False, systemd_booted=False, user="ann")
    for part in ("tmux new -d -s h0", "@reboot", "h0-queue.py serve", "supervisord", "Windows: use WSL"):
        assert part in plain, part
    assert "enable-linger" not in plain and "wsl.conf" not in plain
    assert "sudo loginctl enable-linger ann" in svc.no_service_help(wsl=False, systemd_booted=True, user="ann")
    assert "systemd=true" in svc.no_service_help(wsl=True, systemd_booted=False, user="ann")


def test_an_unknown_command_is_named_and_touches_no_service_manager(capsys, monkeypatch):
    def no_target():
        raise AssertionError("looked for a service manager")
    monkeypatch.setattr(svc, "target", no_target)
    assert svc.main(["bogus"]) == 2
    err = capsys.readouterr().err
    assert err.startswith("unknown command: bogus")
    assert "install | uninstall | start | restart | status | print" in err


def test_the_cron_line_creates_its_log_folder_on_a_fresh_machine(tmp_path):
    import re
    import shlex
    import subprocess
    plain = svc.no_service_help(wsl=False, systemd_booted=False, user="ann")
    line = re.search(r"`@reboot (.+?)` in `crontab -e`", plain).group(1)
    serve = f"python3 -I {shlex.quote(os.path.join(svc.HERE, 'h0-queue.py'))} serve"
    assert serve in line
    r = subprocess.run(["sh", "-c", line.replace(serve, "echo started")], env={"HOME": str(tmp_path), "PATH": "/usr/bin:/bin"},
                       capture_output=True, text=True, check=False)
    assert r.returncode == 0, r.stderr
    assert (tmp_path / ".cache" / "h0" / "queue.log").read_text() == "started\n"
