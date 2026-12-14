import io
import json
import zipfile
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from core.hotkey_manager import HotkeyManager


class _FakeResponse:
    def __init__(self, body: bytes, status: int = 200):
        self._body = body
        self.status = status

    def read(self) -> bytes:
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


def test_updater_token_isolation_and_public_no_token_check(tmp_path, monkeypatch):
    from core.updater import GitHubUpdater

    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(json.dumps({"fishing": {"control_mode": "pc_keyboard"}}), encoding="utf-8")

    seen_auth = []

    def _fake_urlopen(req, timeout=6.0):
        seen_auth.append(req.get_header("Authorization"))
        payload = json.dumps(
            {
                "sha": "pub1234567890fedcba",
                "commit": {
                    "message": "feat: public repo update",
                    "committer": {"date": "2026-12-14T15:00:00Z"},
                },
            }
        ).encode("utf-8")
        return _FakeResponse(payload)

    monkeypatch.setattr("urllib.request.urlopen", _fake_urlopen)

    updater = GitHubUpdater(base_dir=str(tmp_path))
    res = updater.check_for_update()
    assert res["status"] == "update_available"
    assert res["short_sha"] == "pub1234"
    assert seen_auth[-1] is None  # Public check must NOT send Authorization header

    updater.set_token("ghp_secret_read_only_123")
    assert updater.has_token() is True

    # Token MUST live in config/updater_state.json, NEVER in config.json
    assert "ghp_secret_read_only_123" not in cfg_path.read_text(encoding="utf-8")
    state_file = tmp_path / "config" / "updater_state.json"
    assert state_file.is_file()
    assert json.loads(state_file.read_text(encoding="utf-8"))["github_token"] == "ghp_secret_read_only_123"

    updater.check_for_update()
    assert seen_auth[-1] == "Bearer ghp_secret_read_only_123"


def test_updater_apply_update_without_token_on_public_repo(tmp_path, monkeypatch):
    from core.updater import GitHubUpdater

    (tmp_path / "app_gui.py").write_text("OLD", encoding="utf-8")
    buf = io.BytesIO()
    prefix = "trangiabao-dev-Auto-Fishing-Bot-pub1234"
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(f"{prefix}/app_gui.py", "NEW_PUBLIC")

    seen_auth = []

    def _fake_urlopen(req, timeout=30.0):
        seen_auth.append(req.get_header("Authorization"))
        return _FakeResponse(buf.getvalue())

    monkeypatch.setattr("urllib.request.urlopen", _fake_urlopen)
    updater = GitHubUpdater(base_dir=str(tmp_path))
    res = updater.apply_update(target_sha="pub1234567890fedcba")
    assert res["ok"] is True
    assert seen_auth == [None]
    assert (tmp_path / "app_gui.py").read_text(encoding="utf-8") == "NEW_PUBLIC"


def test_updater_check_for_update_states(tmp_path, monkeypatch):
    import urllib.error
    from core.updater import GitHubUpdater

    updater = GitHubUpdater(base_dir=str(tmp_path))
    updater.set_token("ghp_abc")

    commit_payload = json.dumps(
        {
            "sha": "abc1234567890fedcba",
            "commit": {
                "message": "feat: new fishing logic\nextra details",
                "committer": {"date": "2026-12-08T15:00:00Z"},
            },
        }
    ).encode("utf-8")

    monkeypatch.setattr("urllib.request.urlopen", lambda req, timeout=6.0: _FakeResponse(commit_payload))
    res = updater.check_for_update()
    assert res["status"] == "update_available"
    assert res["short_sha"] == "abc1234"
    assert res["message"] == "feat: new fishing logic"

    # When installed_sha matches remote_sha -> up_to_date
    st = updater.load_state()
    st["installed_sha"] = "abc1234567890fedcba"
    updater.save_state(st)
    assert updater.check_for_update()["status"] == "up_to_date"

    # Auth error (HTTP 401)
    def _raise_401(req, timeout=6.0):
        raise urllib.error.HTTPError(req.full_url, 401, "Unauthorized", {}, None)

    monkeypatch.setattr("urllib.request.urlopen", _raise_401)
    assert updater.check_for_update()["status"] == "auth_error"


def test_updater_apply_update_overwrites_code_only_and_preserves_user_data(tmp_path, monkeypatch):
    from core.updater import GitHubUpdater

    # Pre-populate user files that MUST NOT be overwritten
    (tmp_path / "config").mkdir(parents=True, exist_ok=True)
    (tmp_path / "logs").mkdir(parents=True, exist_ok=True)
    archive_dir = tmp_path / "assets" / "B2_DangCau" / "vat_neo_ten" / "archive"
    archive_dir.mkdir(parents=True, exist_ok=True)

    (tmp_path / "config.json").write_text('{"personal": true}', encoding="utf-8")
    (tmp_path / "config" / "farm_config.json").write_text('{"my_fruits": 1}', encoding="utf-8")
    (tmp_path / "logs" / "keep.log").write_text("log line", encoding="utf-8")
    (archive_dir / "my_char.png").write_bytes(b"my_png")
    (tmp_path / "app_gui.py").write_text("OLD_APP_GUI", encoding="utf-8")

    updater = GitHubUpdater(base_dir=str(tmp_path))
    updater.set_token("ghp_valid")

    # Build synthetic GitHub zipball in memory
    buf = io.BytesIO()
    prefix = "trangiabao-dev-Auto-Fishing-Bot-abc1234"
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(f"{prefix}/app_gui.py", "NEW_APP_GUI")
        zf.writestr(f"{prefix}/bot_engine.py", "NEW_BOT_ENGINE")
        zf.writestr(f"{prefix}/core/new_mod.py", "NEW_CORE_MOD")
        zf.writestr(f"{prefix}/ui/obsidian_glass.html", "<html>NEW_UI</html>")
        zf.writestr(f"{prefix}/config.json", '{"personal": false}')
        zf.writestr(f"{prefix}/config/farm_config.json", '{"my_fruits": 999}')
        zf.writestr(f"{prefix}/assets/B2_DangCau/vat_neo_ten/archive/my_char.png", b"OVERWRITTEN")
        zf.writestr(f"{prefix}/assets/B1_QuangCan/new_tpl.png", b"NEW_TPL")

    zip_bytes = buf.getvalue()
    monkeypatch.setattr("urllib.request.urlopen", lambda req, timeout=30.0: _FakeResponse(zip_bytes))

    res = updater.apply_update(target_sha="abc1234567890fedcba")
    assert res["ok"] is True

    # Code, UI, and non-archive assets updated
    assert (tmp_path / "app_gui.py").read_text(encoding="utf-8") == "NEW_APP_GUI"
    assert (tmp_path / "bot_engine.py").read_text(encoding="utf-8") == "NEW_BOT_ENGINE"
    assert (tmp_path / "core" / "new_mod.py").read_text(encoding="utf-8") == "NEW_CORE_MOD"
    assert (tmp_path / "ui" / "obsidian_glass.html").read_text(encoding="utf-8") == "<html>NEW_UI</html>"
    assert (tmp_path / "assets" / "B1_QuangCan" / "new_tpl.png").read_bytes() == b"NEW_TPL"

    # User configs, logs, updater_state, and captured characters preserved
    assert (tmp_path / "config.json").read_text(encoding="utf-8") == '{"personal": true}'
    assert (tmp_path / "config" / "farm_config.json").read_text(encoding="utf-8") == '{"my_fruits": 1}'
    assert (tmp_path / "logs" / "keep.log").read_text(encoding="utf-8") == "log line"
    assert (archive_dir / "my_char.png").read_bytes() == b"my_png"
    assert updater.load_state()["installed_sha"] == "abc1234567890fedcba"


def test_controller_updater_api_and_event(tmp_path, monkeypatch):
    import app_gui

    monkeypatch.setattr(HotkeyManager, "register", lambda self, *a, **kw: None)
    monkeypatch.setattr(HotkeyManager, "unregister_all", lambda self: None)

    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(json.dumps({"fishing": {"control_mode": "pc_keyboard"}}), encoding="utf-8")

    ctrl = app_gui.BotAppController(
        config_path=str(cfg_path),
        logs_dir=str(tmp_path / "logs"),
        start_timers=False,
    )
    try:
        st = ctrl.get_updater_state()
        assert st["has_token"] is False

        ctrl.updater.check_for_update = MagicMock(
            return_value={
                "status": "update_available",
                "remote_sha": "deadbeef1234",
                "short_sha": "deadbee",
                "message": "fix: test",
                "date": "2026-12-08T15:00:00Z",
            }
        )
        res = ctrl.save_github_token("ghp_test_token_1234")
        assert res["status"] == "update_available"
        events = ctrl.poll_events()
        assert any(ev["type"] == "update_available" and ev["short_sha"] == "deadbee" for ev in events)
    finally:
        ctrl.shutdown()


def test_updater_skips_junk_and_backup_assets(tmp_path, monkeypatch):
    from core.updater import GitHubUpdater

    updater = GitHubUpdater(base_dir=str(tmp_path))
    updater.set_token("ghp_valid")

    buf = io.BytesIO()
    prefix = "trangiabao-dev-Auto-Fishing-Bot-def5678"
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        # Must be skipped
        zf.writestr(f"{prefix}/assets/B2_DangCau/dau_cham_than/backup_raw/chamthan_hong.png", b"JUNK")
        zf.writestr(f"{prefix}/assets/B5_TuiDay/raw_samples/1.jpg", b"JUNK")
        zf.writestr(f"{prefix}/assets/B5_TuiDay/thong bao tui da day/1.jpg", b"JUNK")
        zf.writestr(f"{prefix}/assets/B5_TuiDay/tin nhan tui da day/1.jpg", b"JUNK")
        zf.writestr(f"{prefix}/assets/B2_DangCau/vat_neo_ten/archive/badges/mumyua_badge.png", b"JUNK")
        zf.writestr(f"{prefix}/assets/anh_man_hinh_bot_thay.png", b"JUNK")
        zf.writestr(f"{prefix}/assets/debug_test.png", b"JUNK")
        zf.writestr(f"{prefix}/assets/B1_QuangCan/scratch_crop.png", b"JUNK")
        # Must be applied
        zf.writestr(f"{prefix}/assets/B1_QuangCan/inner_phao_cau.png", b"OK_B1")
        zf.writestr(f"{prefix}/assets/B5_TuiDay/toast_tui_day.png", b"OK_B5")
        zf.writestr(f"{prefix}/assets/farm/prompt_space_cyan.png", b"OK_FARM")
        zf.writestr(f"{prefix}/assets/HUONG_DAN_ANH.txt", b"OK_DOC")

    monkeypatch.setattr("urllib.request.urlopen", lambda req, timeout=30.0: _FakeResponse(buf.getvalue()))
    res = updater.apply_update(target_sha="def5678")
    assert res["ok"] is True

    assert not (tmp_path / "assets" / "B2_DangCau" / "dau_cham_than" / "backup_raw" / "chamthan_hong.png").exists()
    assert not (tmp_path / "assets" / "B5_TuiDay" / "raw_samples" / "1.jpg").exists()
    assert not (tmp_path / "assets" / "B5_TuiDay" / "thong bao tui da day" / "1.jpg").exists()
    assert not (tmp_path / "assets" / "B5_TuiDay" / "tin nhan tui da day" / "1.jpg").exists()
    assert not (tmp_path / "assets" / "B2_DangCau" / "vat_neo_ten" / "archive" / "badges" / "mumyua_badge.png").exists()
    assert not (tmp_path / "assets" / "anh_man_hinh_bot_thay.png").exists()
    assert not (tmp_path / "assets" / "debug_test.png").exists()
    assert not (tmp_path / "assets" / "B1_QuangCan" / "scratch_crop.png").exists()

    assert (tmp_path / "assets" / "B1_QuangCan" / "inner_phao_cau.png").read_bytes() == b"OK_B1"
    assert (tmp_path / "assets" / "B5_TuiDay" / "toast_tui_day.png").read_bytes() == b"OK_B5"
    assert (tmp_path / "assets" / "farm" / "prompt_space_cyan.png").read_bytes() == b"OK_FARM"
    assert (tmp_path / "assets" / "HUONG_DAN_ANH.txt").read_bytes() == b"OK_DOC"


def test_prepare_release_config_resets_personal_character_to_auto(tmp_path):
    from build_exe import prepare_release_config

    src_cfg = tmp_path / "src_config.json"
    dst_cfg = tmp_path / "dst_config.json"
    personal = {
        "templates": {
            "b1_quang_can": "assets/B1_QuangCan",
            "b2_vat_neo": "assets/B2_DangCau/vat_neo_ten/archive/columbinaa.png",
            "b2_ten_nhan_vat": "assets/B2_DangCau/vat_neo_ten/archive/columbinaa.png",
        },
        "thresholds": {"b2_cham_than": 0.72},
        "bite_detector": {"mode": "either"},
        "fishing": {
            "selected_character": "columbinaa.png",
            "character_locked": False,
            "control_mode": "emulator_click",
        },
        "ui": {"theme": "moon_smoke", "mascot_id": "electro_cloud"},
    }
    src_cfg.write_text(json.dumps(personal, indent=2), encoding="utf-8")

    out = prepare_release_config(str(src_cfg), str(dst_cfg))
    loaded_dst = json.loads(dst_cfg.read_text(encoding="utf-8"))
    loaded_src = json.loads(src_cfg.read_text(encoding="utf-8"))

    assert out == loaded_dst
    assert loaded_dst["fishing"]["selected_character"] == "__AUTO__"
    assert loaded_dst["fishing"]["character_locked"] is True
    assert loaded_dst["fishing"]["control_mode"] == "pc_keyboard"
    assert loaded_dst["templates"]["b2_ten_nhan_vat"] == "AUTO"
    assert loaded_dst["templates"]["b2_vat_neo"] == "AUTO"
    assert loaded_dst["thresholds"]["b2_cham_than"] == 0.72
    assert loaded_dst["bite_detector"]["mode"] == "either"
    assert loaded_dst["ui"]["mascot_id"] == "electro_cloud"
    # Source config must NOT be mutated
    assert loaded_src["fishing"]["selected_character"] == "columbinaa.png"


def test_updater_resolves_local_sha_from_build_info_and_git_head(tmp_path, monkeypatch):
    from core.updater import GitHubUpdater

    remote_sha = "a5969ee21fc5b47d15251e360b87a018905ca9ed"
    payload = json.dumps(
        {
            "sha": remote_sha,
            "commit": {"message": "fix: test", "committer": {"date": "2026-12-14T15:00:00Z"}},
        }
    ).encode("utf-8")
    monkeypatch.setattr("urllib.request.urlopen", lambda req, timeout=6.0: _FakeResponse(payload))

    # 1. Fallback to .git/HEAD -> .git/refs/heads/main when running from dev repo
    git_dir = tmp_path / ".git" / "refs" / "heads"
    git_dir.mkdir(parents=True)
    (tmp_path / ".git" / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    (git_dir / "main").write_text(remote_sha + "\n", encoding="utf-8")

    updater = GitHubUpdater(base_dir=str(tmp_path))
    assert updater.check_for_update()["status"] == "up_to_date"

    # 2. Fallback to config/build_info.json when packaged without .git
    import shutil
    shutil.rmtree(tmp_path / ".git")
    (tmp_path / "config").mkdir(parents=True, exist_ok=True)
    (tmp_path / "config" / "build_info.json").write_text(
        json.dumps({"build_sha": remote_sha}), encoding="utf-8"
    )
    assert updater.check_for_update()["status"] == "up_to_date"

    # 3. Explicit installed_sha in updater_state.json takes precedence over stale build_info.json
    st = updater.load_state()
    st["installed_sha"] = "old0000000000000000000000000000000000000"
    updater.save_state(st)
    assert updater.check_for_update()["status"] == "update_available"


def test_write_build_info_records_sha(tmp_path, monkeypatch):
    from build_exe import write_build_info

    monkeypatch.setenv("GITHUB_SHA", "deadbeef1234567890abcdef1234567890abcdef")
    out_path = tmp_path / "dist_cfg" / "build_info.json"
    sha = write_build_info(str(tmp_path), str(out_path))
    assert sha == "deadbeef1234567890abcdef1234567890abcdef"
    assert json.loads(out_path.read_text(encoding="utf-8"))["build_sha"] == sha
