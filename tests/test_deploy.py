"""Sanity checks for deploy/: scripts parse, units match what install.sh installs."""

import configparser
import os
import re
import subprocess
from pathlib import Path

import pytest

DEPLOY = Path(__file__).resolve().parent.parent / "deploy"
SCRIPTS = sorted(DEPLOY.glob("*.sh"))
UNIT_FILES = sorted(p for p in DEPLOY.iterdir() if p.suffix in {".service", ".timer"})


def _unit(path: Path) -> configparser.ConfigParser:
    parser = configparser.ConfigParser(strict=False, interpolation=None)
    parser.optionxform = str
    parser.read_string(path.read_text())
    return parser


@pytest.mark.parametrize("script", SCRIPTS, ids=lambda p: p.name)
def test_scripts_are_valid_bash_and_executable(script):
    subprocess.run(["bash", "-n", str(script)], check=True)
    assert os.access(script, os.X_OK), f"{script.name} is not executable"


def test_install_installs_every_unit_in_deploy():
    text = (DEPLOY / "install.sh").read_text()
    listed = re.search(r"UNITS=\((.*?)\)", text, re.S).group(1).split()
    assert sorted(listed) == [p.name for p in UNIT_FILES]


def test_every_timer_has_a_service():
    for timer in DEPLOY.glob("*.timer"):
        assert timer.with_suffix(".service").is_file(), timer.name
        schedule = _unit(timer)["Timer"]
        assert "OnCalendar" in schedule or "OnUnitActiveSec" in schedule, timer.name


def test_app_service_is_memory_capped_and_restarts():
    service = _unit(DEPLOY / "meal-planner.service")["Service"]
    assert service["MemoryMax"] == "300M"
    assert service["Restart"] == "on-failure"
    assert service["User"] == "mealplanner"
    assert service["ExecStart"].endswith("-m app.main")


def test_app_service_may_bind_port_80_but_nothing_more():
    # PORT=80 gives a port-less URL; the service still runs as mealplanner, not root.
    service = _unit(DEPLOY / "meal-planner.service")["Service"]
    assert service["AmbientCapabilities"] == "CAP_NET_BIND_SERVICE"
    assert service["CapabilityBoundingSet"] == "CAP_NET_BIND_SERVICE"
    assert service["NoNewPrivileges"] == "yes"


def test_autodeploy_runs_the_deployed_script_against_the_checkout():
    service = _unit(DEPLOY / "meal-planner-autodeploy.service")
    # The tagged, root-owned copy runs, never the checkout's working tree.
    assert service["Service"]["ExecStart"] == "/opt/meal-planner/current/deploy/update.sh --auto"
    assert service["Service"]["Environment"] == "MEAL_PLANNER_REPO=@REPO@"
    assert "s|@REPO@|$REPO|g" in (DEPLOY / "install.sh").read_text()


def test_only_the_autodeploy_unit_has_a_placeholder():
    for unit in UNIT_FILES:
        if unit.name != "meal-planner-autodeploy.service":
            assert "@" not in unit.read_text(), unit.name


def test_install_warns_when_memory_limits_cannot_work():
    text = (DEPLOY / "install.sh").read_text()
    assert "/sys/fs/cgroup/cgroup.controllers" in text
    assert "cgroup_enable=memory" in text


def test_update_checks_the_deployed_version_via_a_resolved_path():
    text = (DEPLOY / "update.sh").read_text()
    # Resolved at startup: $PREFIX/current is repointed mid-deploy, possibly at
    # a release (before v0.5.0) that has no health-check.sh.
    assert 'HEALTH_CHECK=$(readlink -f "$(dirname "${BASH_SOURCE[0]}")")' in text
    assert 'healthy "$TAG"' in text
    assert 'healthy "$(basename "$PREVIOUS")"' in text
    assert "curl" not in text.split("healthy()", 1)[1].split("}", 1)[0]


# --- update.sh behaviour, in a sandbox -------------------------------------------------
# A copy of update.sh runs against temp dirs, a throwaway git repo, and fake systemctl,
# curl (for health-check.sh) and pip that log what they're asked to do.

SANDBOX_SUBS = {
    "PREFIX=/opt/meal-planner": "PREFIX={root}/opt",
    "DATA_DIR=/var/lib/meal-planner": "DATA_DIR={root}/data",
    "ENV_FILE=/etc/meal-planner/.env": "ENV_FILE={root}/env",
    "exec 9>/run/meal-planner-deploy.lock": "exec 9>{root}/deploy.lock",
    '[[ $EUID -eq 0 ]] || die "run with sudo"': ":",
}


def _fake(path: Path, body: str) -> None:
    path.write_text("#!/usr/bin/env bash\n" + body)
    path.chmod(0o755)


@pytest.fixture
def sandbox(tmp_path):
    root = tmp_path
    script = (DEPLOY / "update.sh").read_text()
    for old, new in SANDBOX_SUBS.items():
        assert old in script, f"update.sh changed: {old!r} not found"
        script = script.replace(old, new.format(root=root))
    bin_dir = root / "bin"
    bin_dir.mkdir()
    deploy = root / "deploy"
    deploy.mkdir()
    _fake(deploy / "update.sh", script.removeprefix("#!/usr/bin/env bash\n"))
    _fake(deploy / "health-check.sh", (DEPLOY / "health-check.sh").read_text().split("\n", 1)[1])
    calls = root / "calls"
    # /health answers with $root/health if it exists; a restart serves $root/health-after
    _fake(bin_dir / "curl", f"[[ -f {root}/health ]] && cat {root}/health || exit 7\n")
    _fake(bin_dir / "sleep", ":\n")  # health-check.sh waits between tries
    _fake(bin_dir / "journalctl", ":\n")
    _fake(
        bin_dir / "systemctl",
        f'echo "systemctl $*" >>{calls}\n'
        f"[[ $1 == restart && -f {root}/health-after ]] && cp {root}/health-after {root}/health\n"
        # the backup service copies the database to today's dated file, like app.backup
        f"if [[ $* == 'start meal-planner-backup.service' ]]; then\n"
        f"  mkdir -p {root}/data/backups\n"
        f"  cp {root}/data/meal-planner.db {root}/data/backups/meal-planner-$(date +%F).db\n"
        "fi\n"
        "exit 0\n",
    )
    venv_bin = root / "opt" / "venv" / "bin"
    venv_bin.mkdir(parents=True)
    _fake(venv_bin / "pip", f'echo "pip $*" >>{calls}\n')
    (root / "opt" / "releases").mkdir()

    repo = root / "repo"
    git = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    for tag in ["v0.10.1", "v0.10.2"]:
        (repo / "VERSION").write_text(tag)
        subprocess.run([*git, "add", "VERSION"], check=True)
        subprocess.run([*git, "commit", "-q", "-m", tag], check=True)
        subprocess.run([*git, "tag", tag], check=True)

    def running(tag: str) -> None:
        release = root / "opt" / "releases" / tag
        release.mkdir(exist_ok=True)
        (root / "opt" / "current").unlink(missing_ok=True)
        (root / "opt" / "current").symlink_to(release)

    def health(version: str | None, after: str | None = None) -> None:
        for name, v in [("health", version), ("health-after", after)]:
            path = root / name
            path.unlink(missing_ok=True)
            if v:
                path.write_text(f'{{"status": "ok", "version": "{v}"}}')

    def run(*args: str) -> subprocess.CompletedProcess[str]:
        env = {
            **os.environ,
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
            "MEAL_PLANNER_REPO": str(repo),
        }
        return subprocess.run(
            ["bash", str(deploy / "update.sh"), *args], env=env, capture_output=True, text=True
        )

    def logged() -> str:
        return calls.read_text() if calls.exists() else ""

    def database(content: str) -> None:
        (root / "data").mkdir(exist_ok=True)
        (root / "data" / "meal-planner.db").write_text(content)

    def backups() -> dict[str, str]:
        folder = root / "data" / "backups"
        return {p.name: p.read_text() for p in sorted(folder.iterdir())} if folder.exists() else {}

    return type(
        "Sandbox",
        (),
        {
            "running": running,
            "health": health,
            "run": run,
            "calls": logged,
            "database": database,
            "backups": backups,
        },
    )


def test_update_leaves_a_healthy_current_release_alone(sandbox):
    sandbox.running("v0.10.2")
    sandbox.health("0.10.2")
    result = sandbox.run()
    assert result.returncode == 0, result.stderr
    assert "v0.10.2 is already running" in result.stdout
    assert "pip" not in sandbox.calls() and "restart" not in sandbox.calls()


def test_update_force_reinstalls_the_current_release(sandbox):
    sandbox.running("v0.10.2")
    sandbox.health("0.10.2", after="0.10.2")
    result = sandbox.run("--force")
    assert result.returncode == 0, result.stderr
    assert "pip install" in sandbox.calls()
    assert "systemctl restart meal-planner.service" in sandbox.calls()
    assert "v0.10.2 is up" in result.stdout


def test_update_reinstalls_a_current_release_that_is_not_healthy(sandbox):
    sandbox.running("v0.10.2")
    sandbox.health(None, after="0.10.2")  # down until restarted
    result = sandbox.run()
    assert result.returncode == 0, result.stderr
    assert "not answering" in result.stdout
    assert "systemctl restart meal-planner.service" in sandbox.calls()


def test_update_deploys_a_newer_release(sandbox):
    sandbox.running("v0.10.1")
    sandbox.health("0.10.1", after="0.10.2")
    result = sandbox.run()
    assert result.returncode == 0, result.stderr
    assert "Deploying v0.10.2 (was v0.10.1)" in result.stdout
    assert "systemctl restart meal-planner.service" in sandbox.calls()


def test_update_rejects_unknown_options(sandbox):
    result = sandbox.run("--frce")
    assert result.returncode != 0
    assert "unknown option --frce" in result.stderr


def test_deploy_keeps_its_own_copy_of_the_backup_before_migrating(sandbox):
    # Bug: the pre-deploy backup and the nightly one shared today's dated file, so a
    # nightly backup after the deploy replaced the only copy from before its migrations.
    sandbox.running("v0.10.1")
    sandbox.health("0.10.1", after="0.10.2")
    sandbox.database("before v0.10.2")
    result = sandbox.run()
    assert result.returncode == 0, result.stderr
    (dated,) = [n for n in sandbox.backups() if re.fullmatch(r"meal-planner-[\d-]{10}\.db", n)]
    (kept,) = [n for n in sandbox.backups() if n != dated]
    assert re.fullmatch(r"meal-planner-before-v0\.10\.2-\d{8}T\d{6}\.db", kept), kept
    assert sandbox.backups()[kept] == "before v0.10.2"
    assert f"Kept a copy from before v0.10.2: {kept}" in result.stdout


def test_deploy_keeps_only_the_newest_three_pre_deploy_copies(sandbox, tmp_path):
    folder = tmp_path / "data" / "backups"
    folder.mkdir(parents=True)
    old = [f"meal-planner-before-v0.9.{i}-2026010{i}T000000.db" for i in range(1, 5)]
    for i, name in enumerate(old):
        (folder / name).write_text("old")
        os.utime(folder / name, (1_000_000 + i, 1_000_000 + i))
    sandbox.running("v0.10.1")
    sandbox.health("0.10.1", after="0.10.2")
    sandbox.database("db")
    assert sandbox.run().returncode == 0
    names = sandbox.backups()
    kept = sorted(n for n in names if n.startswith("meal-planner-before-"))
    assert len(kept) == 3
    assert old[2] in kept and old[3] in kept, "the two newest old copies stay"
    assert any(n.startswith("meal-planner-before-v0.10.2-") for n in kept)
