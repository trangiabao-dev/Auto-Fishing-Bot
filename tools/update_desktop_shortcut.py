import os
import sys
import subprocess

_DEFAULT_EXE = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "dist", "AutoFishingBot", "AutoFishingBot.exe",
)


def create_or_update_shortcut(
    target_path: str = _DEFAULT_EXE,
    shortcut_name: str = "Auto Fishing Tool.lnk"
) -> bool:
    """Tạo hoặc cập nhật shortcut ngoài Desktop trỏ tới file exe mới nhất."""
    target_path = os.path.abspath(target_path)
    if not os.path.exists(target_path):
        print(f"❌ Target path không tồn tại: {target_path}")
        return False

    working_dir = os.path.dirname(target_path)
    
    # Dùng PowerShell WScript.Shell để tạo .lnk chuẩn của Windows
    ps_script = f"""
$WshShell = New-Object -ComObject WScript.Shell
$Desktop = [System.Environment]::GetFolderPath([System.Environment+SpecialFolder]::Desktop)
$ShortcutPath = Join-Path $Desktop '{shortcut_name}'
$Shortcut = $WshShell.CreateShortcut($ShortcutPath)
$Shortcut.TargetPath = '{target_path}'
$Shortcut.WorkingDirectory = '{working_dir}'
$Shortcut.IconLocation = '{target_path},0'
$Shortcut.Description = 'Auto Fishing Bot - Play Together Pro Edition'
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
