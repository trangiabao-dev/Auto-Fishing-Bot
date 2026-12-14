import os
import sys
import subprocess

_DEFAULT_EXE = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "dist", "Auto Fishing Pro", "Auto Fishing Pro.exe",
)


def create_or_update_shortcut(
    target_path: str = _DEFAULT_EXE,
    shortcut_name: str = "Auto Fishing Pro.lnk"
) -> bool:
    """Tạo hoặc cập nhật shortcut ngoài Desktop trỏ tới file exe mới nhất."""
    target_path = os.path.abspath(target_path)
    if not os.path.exists(target_path):
        print(f"❌ Target path không tồn tại: {target_path}")
        return False

    working_dir = os.path.dirname(target_path)
    ico_candidate = os.path.join(working_dir, "assets", "app_icon.ico")
    icon_loc = f"{ico_candidate},0" if os.path.isfile(ico_candidate) else f"{target_path},0"
    t_esc = target_path.replace("'", "''")
    w_esc = working_dir.replace("'", "''")
    i_esc = icon_loc.replace("'", "''")
    s_esc = shortcut_name.replace("'", "''")

    # Dùng PowerShell WScript.Shell để tạo .lnk chuẩn của Windows (không bị đuôi '- Shortcut')
    ps_script = f"""
$WshShell = New-Object -ComObject WScript.Shell
$Desktop = [System.Environment]::GetFolderPath([System.Environment+SpecialFolder]::Desktop)
$OldShortcut = Join-Path $Desktop 'Auto Fishing Tool.lnk'
if (Test-Path $OldShortcut) {{ Remove-Item $OldShortcut -Force -ErrorAction SilentlyContinue }}
$ShortcutPath = Join-Path $Desktop '{s_esc}'
$Shortcut = $WshShell.CreateShortcut($ShortcutPath)
$Shortcut.TargetPath = '{t_esc}'
$Shortcut.WorkingDirectory = '{w_esc}'
$Shortcut.IconLocation = '{i_esc}'
$Shortcut.Description = 'Auto Fishing Pro - Play Together'
$Shortcut.Save()
Write-Host "SUCCESS: $ShortcutPath"
"""
    result = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_script],
        capture_output=True,
        text=True
    )
    
    if "SUCCESS:" in result.stdout:
        print(f"✅ Đã tạo/cập nhật phím tắt Desktop thành công:")
        print(f"   Trỏ tới: {target_path}")
        return True
    else:
        print(f"⚠️ Không thể tạo shortcut qua PowerShell: {result.stderr.strip() or result.stdout.strip()}")
        return False

if __name__ == "__main__":
    success = create_or_update_shortcut()
    sys.exit(0 if success else 1)
