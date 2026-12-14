import json
import os
import sys
import shutil
import subprocess


def prepare_release_config(src_config_path: str, dst_config_path: str) -> dict:
    """Writes a sanitized distribution config.json defaulting to AUTO character & pc_keyboard."""
    with open(src_config_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    templates = data.setdefault("templates", {})
    templates["b2_ten_nhan_vat"] = "AUTO"
    templates["b2_vat_neo"] = "AUTO"

    fishing = data.setdefault("fishing", {})
    fishing["selected_character"] = "__AUTO__"
    fishing["character_locked"] = True
    fishing["control_mode"] = "pc_keyboard"

    os.makedirs(os.path.dirname(os.path.abspath(dst_config_path)), exist_ok=True)
    with open(dst_config_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    return data


def write_build_info(base_dir: str, dst_path: str) -> str:
    """Writes build_info.json with the commit SHA so packaged releases know their baseline version."""
    from core.updater import resolve_local_sha

    sha = os.environ.get("GITHUB_SHA", "").strip() or resolve_local_sha(base_dir)
    if sha:
        os.makedirs(os.path.dirname(dst_path), exist_ok=True)
        with open(dst_path, "w", encoding="utf-8") as f:
            json.dump({"build_sha": sha}, f, indent=2)
    return sha

def get_pyinstaller_command(base_dir: str) -> list:
    """Builds the PyInstaller command list, attaching assets/app_icon.ico when present."""
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm",
        "--onedir",
        "--windowed",
        "--name", "Auto Fishing Pro",
        "--hidden-import", "pynput.keyboard._win32",
        "--hidden-import", "pynput.mouse._win32",
        "--hidden-import", "mss",
        "--hidden-import", "cv2",
        "--hidden-import", "clr",
        "--hidden-import", "webview",
        "--hidden-import", "webview.platforms.winforms",
        "--hidden-import", "System.Windows.Forms",
        "--hidden-import", "System.Drawing",
        "--collect-all", "webview",
        "--collect-all", "clr_loader",
        "--collect-all", "pythonnet",
        "--exclude-module", "app_gui",
        "--exclude-module", "bot_engine",
        "--exclude-module", "core",
        "--exclude-module", "ui",
    ]
    icon_path = os.path.join(base_dir, "assets", "app_icon.ico")
    if os.path.isfile(icon_path):
        cmd.extend(["--icon", icon_path])
    cmd.append("launcher.py")
    return cmd


def build():
    print("🚀 Bắt đầu đóng gói AutoFishingBot sang .exe (Bản tối ưu dung lượng)...")
    base_dir = os.path.dirname(os.path.abspath(__file__))
    os.chdir(base_dir)

    # PyInstaller chỉ đóng gói runtime code, không nhúng trùng lặp assets vào _internal
    cmd = get_pyinstaller_command(base_dir)
    
    res = subprocess.run(cmd)
    if res.returncode != 0:
        print("❌ Lỗi khi đóng gói PyInstaller!")
        return res.returncode

    dist_dir = os.path.join(base_dir, "dist", "Auto Fishing Pro")
    dst_assets = os.path.join(dist_dir, "assets")
    dst_config = os.path.join(dist_dir, "config.json")

    # Loại bỏ thư viện video ffmpeg nặng ~29.5MB không dùng tới (bot chỉ xử lý ảnh tĩnh)
    ffmpeg_dll = os.path.join(dist_dir, "_internal", "cv2", "opencv_videoio_ffmpeg500_64.dll")
    if os.path.exists(ffmpeg_dll):
        try:
            os.remove(ffmpeg_dll)
            print("🧹 Đã loại bỏ opencv_videoio_ffmpeg500_64.dll (tiết kiệm ~29.5MB).")
        except Exception as e:
            print(f"⚠️ Không thể xóa ffmpeg dll: {e}")

    # Đảm bảo assets và config.json nằm trực tiếp cùng cấp với AutoFishingBot.exe để người dùng dễ tinh chỉnh
    if os.path.exists(dst_assets):
        shutil.rmtree(dst_assets)

    # Chỉ copy các template thực tế cần thiết, lọc bỏ ảnh mẫu test, archive và ảnh debug
    def ignore_junk(folder, contents):
        ignored = []
        rel_folder = os.path.relpath(folder, os.path.join(base_dir, "assets")).replace("\\", "/")
        for c in contents:
            if c in ("raw_samples", "backup_raw", "thong bao tui da day", "tin nhan tui da day", "__pycache__", "badges") or c.startswith(("im1_", "im2_", "user_im", "debug_", "scratch_")):
                ignored.append(c)
            elif c == "archive" and rel_folder != "B2_DangCau/vat_neo_ten":
                ignored.append(c)
            # Bỏ qua các ảnh chụp màn hình debug/thử nghiệm ở thư mục gốc assets/
            elif rel_folder == "." and (c.endswith((".jpg", ".png")) and c not in ("prompt_space_cyan.png", "prompt_space_brown_1080p.png")):
                ignored.append(c)
            elif c == "anh_man_hinh_bot_thay.png":
                ignored.append(c)
        return ignored

    shutil.copytree(os.path.join(base_dir, "assets"), dst_assets, ignore=ignore_junk)
    prepare_release_config(os.path.join(base_dir, "config.json"), dst_config)

    # Copy Obsidian Glass HTML/Win32 UI bundle & external Python code (for thin-shell GitHub auto-updates)
    for py_name in ("app_gui.py", "bot_engine.py"):
        shutil.copy2(os.path.join(base_dir, py_name), os.path.join(dist_dir, py_name))

    dst_core = os.path.join(dist_dir, "core")
    if os.path.exists(dst_core):
        shutil.rmtree(dst_core)
    shutil.copytree(
        os.path.join(base_dir, "core"),
        dst_core,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )

    dst_ui = os.path.join(dist_dir, "ui")
    if os.path.exists(dst_ui):
        shutil.rmtree(dst_ui)
    shutil.copytree(
        os.path.join(base_dir, "ui"),
        dst_ui,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )

    # Đảm bảo thư mục config có sẵn cho farm_config.json
    dst_cfg_dir = os.path.join(dist_dir, "config")
    os.makedirs(dst_cfg_dir, exist_ok=True)
    src_farm_cfg = os.path.join(base_dir, "config", "farm_config.json")
    if os.path.exists(src_farm_cfg):
        shutil.copy2(src_farm_cfg, os.path.join(dst_cfg_dir, "farm_config.json"))
    write_build_info(base_dir, os.path.join(dst_cfg_dir, "build_info.json"))

    # Đảm bảo thư mục debug_hut_ca và telemetry có sẵn cấu trúc (kèm file giữ chỗ để zip không bỏ sót thư mục rỗng)
    os.makedirs(os.path.join(dist_dir, "debug_hut_ca", "anh"), exist_ok=True)
    os.makedirs(os.path.join(dist_dir, "debug_hut_ca", "debug"), exist_ok=True)
    os.makedirs(os.path.join(dist_dir, "telemetry"), exist_ok=True)
    with open(os.path.join(dist_dir, "telemetry", ".gitkeep"), "w") as f:
        pass
    os.makedirs(os.path.join(dist_dir, "logs", "snapshots"), exist_ok=True)
    with open(os.path.join(dist_dir, "logs", ".gitkeep"), "w") as f:
        pass

    # Nén file zip phân phối
    zip_out = os.path.join(base_dir, "dist", "AutoFishingBot-Standalone")
    zip_file = zip_out + ".zip"
    if os.path.exists(zip_file):
        os.remove(zip_file)
    shutil.make_archive(zip_out, 'zip', os.path.dirname(dist_dir), os.path.basename(dist_dir))

    # Tự động cập nhật phím tắt ngoài Desktop để người dùng click ngay
    exe_target = os.path.join(dist_dir, "Auto Fishing Pro.exe")
    try:
        from tools.update_desktop_shortcut import create_or_update_shortcut
        create_or_update_shortcut(exe_target)
    except Exception as e:
        print(f"⚠️ Không thể cập nhật shortcut Desktop tự động: {e}")

    print(f"\n✅ ĐÓNG GÓI THÀNH CÔNG (TỐI ƯU DUNG LƯỢNG)!")
    print(f"📁 Thư mục chạy trực tiếp: {dist_dir}")
    print(f"📦 File nén mang đi máy khác: {zip_file} ({os.path.getsize(zip_file) / (1024*1024):.1f} MB)")
    return 0

if __name__ == "__main__":
    raise SystemExit(build())
