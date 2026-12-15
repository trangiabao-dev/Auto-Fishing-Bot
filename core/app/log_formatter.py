"""Log classification, simplified Vietnamese ticker formatting, and Win32 clipboard copy."""
from __future__ import annotations

import ctypes
import re
from typing import Optional, Tuple


def copy_text_to_clipboard_win32(text: str) -> bool:
    """Copies UTF-16 text to Windows clipboard without requiring Tkinter."""
    if not hasattr(ctypes, "windll"):
        return False
    try:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        cf_unicodetext = 13
        gmem_moveable = 0x0002

        data = (text + "\0").encode("utf-16-le")
        h_mem = kernel32.GlobalAlloc(gmem_moveable, len(data))
        if not h_mem:
            return False
        ptr = kernel32.GlobalLock(h_mem)
        if not ptr:
            kernel32.GlobalFree(h_mem)
            return False
        ctypes.memmove(ptr, data, len(data))
        kernel32.GlobalUnlock(h_mem)

        if not user32.OpenClipboard(0):
            kernel32.GlobalFree(h_mem)
            return False
        try:
            user32.EmptyClipboard()
            user32.SetClipboardData(cf_unicodetext, h_mem)
            return True
        finally:
            user32.CloseClipboard()
    except Exception:
        return False


class LogFormatter:
    """Pure formatting helper translating engine messages into UI tags and concise summaries."""

    @staticmethod
    def classify_fishing_debug_tag(msg: str) -> Optional[str]:
        if "PHÁT HIỆN" in msg or "HOÀN THÀNH" in msg or "✅" in msg:
            return "SUCCESS"
        if "CẢNH BÁO" in msg or "HẾT GIỜ" in msg or "⚠️" in msg:
            return "WARN"
        if "LỖI" in msg or "⏹" in msg:
            return "ALERT"
        if "📊" in msg:
            return "STATS"
        if any(k in msg for k in ("🔍", "🚀", "🎣", "🔧", "🔄")):
            return "INFO"
        return None

    @staticmethod
    def format_fishing_simple(msg: str, fish_count: int) -> Optional[Tuple[str, str]]:
        if any(
            skip in msg
            for skip in ("⏱ [ĐO ĐẠC]", "└ tốn nhiều nhất", "[HIỆU NĂNG]", "record_full", "corpus/stuck", "tự động dọn dẹp")
        ):
            return None

        if "Đã thấy nút Quăng Cần" in msg:
            m = re.search(r"Click(?: an toàn)? tại \((\d+),\s*(\d+)\)", msg)
            coords = f" tại ({m.group(1)}, {m.group(2)})" if m else ""
            return (f"🎣 [BƯỚC 1] Đã quăng cần câu{coords}", "STEP_CAST")

        if "Chờ Dấu Chấm Than -> Giật Cần" in msg and "==>" in msg:
            return ("🎯 [BƯỚC 2] Cần đã ở dưới nước, đang chờ cá cắn...", "STEP_WAIT")

        if "Định vị nhân vật" in msg:
            m = re.search(r"vùng đầu = \((\d+),\s*(\d+)", msg)
            coords = f" tại ({m.group(1)}, {m.group(2)})" if m else ""
            return (f"👤 Đã khóa vị trí nhân vật{coords}", "STEP_INFO")

        if "PHÁT HIỆN DẤU CHẤM THAN" in msg:
            m = re.search(r"tại (\d+),\s*(\d+)", msg)
            coords = f" tại ({m.group(1)}, {m.group(2)})" if m else ""
            return (f"⚡ [BƯỚC 2] CÁ CẮN! Dấu '!'{coords}", "STEP_BITE")

        if "KÍCH HOẠT:" in msg:
            m = re.search(r"tại(?: nút bấm)? \((\d+),\s*(\d+)\)", msg)
            coords = f" tại ({m.group(1)}, {m.group(2)})" if m else ""
            return (f"💥 Đã bấm giật cần{coords}!", "STEP_BITE")

        if "Lưu Cá Vào Balo" in msg and "==>" in msg:
            return ("📦 [BƯỚC 3] Đang chờ kéo cá lên...", "STEP_WAIT")

        if "Đã thấy popup Bảo Quản" in msg or "Đã thấy nút Bảo Quản" in msg:
            return ("📦 [BƯỚC 3] ĐÃ BẢO QUẢN CÁ! (+1 cá 🐟)", "STEP_KEEP")

        if "HOÀN THÀNH 1 VÒNG CÂU" in msg:
            sep = "━" * 32
            return (f"{sep}\n✨ XONG 1 VÒNG CÂU (Tổng: {fish_count} con 🐟)\n{sep}", "ROUND_COMPLETE")

        if "TỰ SỬA TRẠNG THÁI" in msg:
            if "Nút Giật Cần vẫn còn" in msg:
                return ("🔄 [TỰ SỬA] Nút Giật Cần còn -> Canh cá tiếp...", "STEP_ADJUST")
            if "Bảo quản" in msg:
                return ("🔄 [TỰ SỬA] Thấy Bảo Quản -> Nhận cá...", "STEP_ADJUST")
            return ("🔄 [TỰ SỬA] Tự nắn chỉnh theo màn hình!", "STEP_ADJUST")

        if "ĐỨT DÂY / HỤT CÁ" in msg:
            return ("⚠️ Đứt dây / hụt cá -> Quăng cần mới.", "STEP_WARN")

        if "CHẶN BONG BÓNG" in msg:
            return ("🛡️ Bỏ qua bóng nhiệm vụ/mong muốn.", "STEP_INFO")

        if "Sửa Cần" in msg or "sửa cần" in msg.lower():
            if "Đã định vị nút Sửa Cần" in msg:
                return ("🔧 [SỬA CẦN] Đã bấm trả tiền sửa...", "STEP_REPAIR")
            if "Đang chờ nút xanh OK" in msg:
                return ("🔧 [SỬA CẦN] Đang chờ sửa chữa...", "STEP_REPAIR")
            if "Đã định vị nút OK" in msg or "Click nút OK sửa cần" in msg:
                return ("🔧 [SỬA CẦN] Đã bấm nút OK xác nhận!", "STEP_REPAIR")
            if "SỬA CẦN HOÀN THÀNH" in msg:
                return ("✅ [SỬA CẦN] Sửa chữa hoàn tất! Tiếp tục.", "STEP_REPAIR")

        if "BOT ĐÃ KHỞI ĐỘNG" in msg:
            return ("🚀 BOT ĐÃ BẮT ĐẦU (F2 để dừng).", "ROUND_COMPLETE")

        if "BOT ĐÃ DỪNG" in msg:
            return ("⏹ BOT ĐÃ DỪNG (F1 để tiếp tục).", "STEP_WARN")

        if "KẸT >30s" in msg:
            return ("⚠️ Cảnh báo: Kẹt >30s! Đã lưu ảnh.", "STEP_WARN")

        return None

    @staticmethod
    def build_ticker(simple_text: Optional[str], fish_count: int) -> Optional[str]:
        if not simple_text:
            return None
        clean = simple_text.replace("\n", " ").strip()
        if "━" in clean:
            clean = f"✨ Xong 1 vòng ({fish_count} cá)"
        return (clean[:37] + "…") if len(clean) > 38 else clean

    @staticmethod
    def classify_farm_tag(msg: str) -> str:
        if "ĐÃ THU HOẠCH" in msg or "THU HOẠCH THÀNH CÔNG" in msg or "🎉" in msg or "✨" in msg:
            return "HARVEST"
        if "BỎ QUA" in msg or "khổng lồ" in msg.lower() or "vượt ngưỡng" in msg.lower() or ">= " in msg:
            return "SKIP_HEAVY"
        if "ĐẦY TÚI" in msg or "Túi đã đầy" in msg:
            return "BAG_FULL"
        if "BÁN" in msg or "Oliver" in msg:
            return "SELL"
        if "⚠️" in msg or "LỖI" in msg:
            return "WARN"
        return "INFO"