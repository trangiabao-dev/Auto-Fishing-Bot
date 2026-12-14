# 🎣 Auto Fishing Pro (Play Together)

> Bot tự động câu cá & nông trại cho **Play Together** bằng Thị giác máy tính (**OpenCV / NumPy**), hoạt động **100% offline** trên Windows, không đọc/ghi bộ nhớ game. Hỗ trợ cả **bản PC** và **giả lập Android (LDPlayer / BlueStacks)** trên mọi độ phân giải.

---

## 🌟 Tính Năng Hiện Có

### 1. Câu Cá Tự Động Đa Môi Trường & Đa Độ Phân Giải
- **2 chế độ điều khiển tách biệt (`PC · F/Space` vs `LDPlayer`):**
  - **PC (`pc_keyboard`):** Dùng phím cứng DirectInput (`F` quăng/giật cần, `Space` bảo quản cá/OK sửa cần), triệt tiêu 100% rủi ro click nhầm nút `Khoe` hoặc `Bán tức thì`. Có cơ chế **tự thoát ô Chat khẩn cấp** nếu bạn đang gõ chữ mà cá cắn.
  - **Giả lập (`emulator_click`):** Tự khóa khung hiển thị bên trong **LDPlayer / BlueStacks**, click vào vùng an toàn của nút Quăng Cần (`CastButtonGuard`), nút Giật Cần và vùng lõi phải của nút Bảo Quản (`Safe Core Zone`).
- **Định vị nhân vật linh hoạt 3 cách (`core/plate_locator.py`):**
  - `✨ Tự động (Mọi nhân vật)`: Tự nhận diện bảng tên xanh lá và bảng tên cặp đôi nền tím gần tâm màn hình, giữ khóa mục tiêu (`Sticky Anchor`) khi xoay camera.
    - *Lưu ý:* Nên tự ấn nút **Chụp** để lưu tên riêng và chọn đúng tên mình trong mục chọn nhân vật để bot nhận diện ổn định và chính xác nhất (đặc biệt khi đứng gần nhiều người chơi khác).
  - `📷 Chụp tên`: Bấm chụp trực tiếp ngay trong app để cắt và chuẩn hóa bảng tên của riêng bạn.
  - **Chọn tên có sẵn** trong danh sách đã lưu (`assets/B2_DangCau/vat_neo_ten/archive/`).
  - **Dự phòng khi bị bạn bè đứng đè tên:** Giữ vùng đầu cũ nếu tên bị che khi đang câu; nếu bị che ngay từ lúc bấm `F1`, tự chuyển sang quét vùng đầu tâm màn hình sau `2.0s` và khóa lại ngay khi tên lộ ra.
- **Nhận diện dấu `!` tốc độ cao & chống báo giả:**
  - Kết hợp đối chiếu mẫu đa tỉ lệ + đảo cực trên nền tuyết/băng sáng (`BiteTemplateBank`) và bộ phát hiện chuyển động bất biến màu (`BiteDetector`).
  - Lọc hành lang trục dọc trên đầu nhân vật (chặn tai thỏ, mũ, thú cưng của người đứng cạnh), `StaticVeto` (chặn vật tĩnh) và `CloudVeto` (chặn bong bóng nhiệm vụ/mong muốn).
- **Xử lý tự động toàn chu trình:**
  - **Mở gói thẻ (`B6_GoiThe`):** Tự động xử lý khi câu trúng gói thẻ.
  - **Sửa cần tự động (`Stage Repair`):** Phát hiện hỏng cần $\rightarrow$ bấm nút sửa $\rightarrow$ xác nhận `OK`.
  - **Cảnh báo Đầy Túi (`Bag Full`):** Phát hiện thông báo đầy túi, phát âm thanh cảnh báo và dừng bot an toàn.
  - **Tự phục hồi trạng thái (`Self-Healing`):** Phát hiện nút Giật Cần bị pet che, phục hồi khi lag hoặc hụt lệnh quăng cần.

### 2. Chế Độ Nông Trại & Giao Diện Hiện Đại
- **Nông Trại (`F5` / `F6`):** Hỗ trợ tự động hóa thao tác nông trại trong tab riêng (`Nông Trại`).
- **Giao diện `Obsidian Glass` (PyWebView + WebView2):**
  - Đổi nhiều chủ đề giao diện (`ui/chu_de/`), linh vật tương tác (`ui/pet/`), chế độ thu gọn (`Mini-mode`), và ghim nổi trên game (`Always on Top`).
  - **Tự động cập nhật (`core/updater.py`):** Kiến trúc **Thin-Shell Launcher** (`launcher.py`) giữ mã nguồn nhẹ bên ngoài để cập nhật bản vá trực tiếp từ GitHub Releases mà vẫn bảo toàn `config.json` và tên nhân vật bạn đã chụp.

---

## 🚀 Hướng Dẫn Cài Đặt & Sử Dụng (Dành Cho Người Dùng)

### Cách 1: Tải bản chạy ngay (Không cần cài Python)
1. Vào mục [**Releases**](https://github.com/trangiabao-dev/Auto-Fishing-Bot/releases/latest) và tải file **`AutoFishingBot-Standalone.zip`**.
2. Giải nén toàn bộ thư mục ra ổ cứng (ví dụ `D:\Auto Fishing Pro\`).
3. Nhấp đúp **`Start_Bot.bat`** (hoặc **`Auto Fishing Pro.exe`**).
   - Nếu Windows hiện màn hình xanh *Windows protected your PC*, bấm **More info** $\rightarrow$ **Run anyway** ở lần mở đầu tiên.
   - Lần chạy đầu tiên app sẽ tự tạo shortcut **`Auto Fishing Pro`** ngoài Desktop.

### Cách 2: Chạy từ mã nguồn (Dành cho lập trình viên)
- Yêu cầu: **Windows 10/11**, **Python 3.11+**.
```powershell
pip install -r requirements.txt
python app_gui.py
```
*(Hoặc nhấp đúp `CaiDat.bat` rồi chạy `ChayTool.bat`.)*

### Thao tác câu cá nhanh
1. Mở game **Play Together** (bản PC hoặc LDPlayer/BlueStacks), cầm cần câu đứng sát mép nước.
2. Chọn chế độ **`PC · F/Space`** hoặc **`LDPlayer`**.
3. Chọn **`✨ Tự động (Mọi nhân vật)`** (hoặc bấm **`Chụp`** để lưu tên riêng).
4. Nhấn **`F1`** để bắt đầu câu, nhấn **`F2`** bất kỳ lúc nào để dừng.

---

## 🛠️ Dành Cho Phát Triển & Đóng Gói

- **Chạy kiểm thử tự động:**
  ```powershell
  pip install -r requirements-dev.txt
  python -m pytest -q
  ```
- **Đóng gói bản Standalone (`dist/Auto Fishing Pro/`):**
  ```powershell
  python -X utf8 build_exe.py
  ```
  Script `build_exe.py` tự động chuẩn hóa `dist/Auto Fishing Pro/config.json` về chế độ mặc định (`__AUTO__`, `pc_keyboard`) và nhúng icon `assets/app_icon.ico`.

---

## 📁 Cấu Trúc Thư Mục Chính

```text
Auto-Fishing-Bot/
├── app_gui.py              # Giao diện PyWebView (Obsidian Glass) & điều phối controller
├── bot_engine.py           # State Machine câu cá (STAGE_1, STAGE_2, STAGE_3, STAGE_REPAIR)
├── launcher.py             # Thin-Shell entrypoint cho bản đóng gói .exe
├── build_exe.py            # Đóng gói PyInstaller & chuẩn hóa config phát hành
├── config.json             # Cấu hình ngưỡng, phím tắt, giao diện và nhân vật
├── core/
│   ├── plate_locator.py    # Định vị tên nhân vật (AUTO / Template / Cặp đôi) & Sticky Anchor
│   ├── scale_aware.py      # Đối chiếu dấu '!' đa tỉ lệ, đảo cực nền tuyết, lọc hành lang đầu
│   ├── bite_detector.py    # Phát hiện dấu '!' theo chuyển động & tương phản Lab (không phụ thuộc màu)
│   ├── bite_policy.py      # Chính sách kích hoạt TriggerPolicy (either)
│   ├── region_scan.py      # Quét nhanh vùng UI cố định (Quăng/Giật/Bảo Quản/Sửa Cần/Túi Đầy)
│   ├── cast_button_guard.py# Khóa vùng HUD Quăng Cần & chống click nhầm nút [X]
│   ├── static_veto.py      # Chặn vật thể tĩnh đứng yên
│   ├── shape_veto.py       # Chặn bong bóng nhiệm vụ/mong muốn (CloudVeto)
│   ├── farm_engine.py      # Tự động hóa nông trại
│   ├── input_sim.py        # DirectInput scancode (F/Space) & click mô phỏng đường cong Bezier
│   ├── screen_capture.py   # Chụp màn hình tốc độ cao (mss) & khóa viewport giả lập
│   └── updater.py          # Tự động kiểm tra và cập nhật nóng từ GitHub Releases
├── ui/                     # Giao diện HTML/CSS/JS, chủ đề (ui/chu_de/) & linh vật (ui/pet/)
├── assets/                 # Mẫu nhận diện các bước B1..B6 & app_icon.ico
└── tests/                  # Bộ unit test pytest
```
