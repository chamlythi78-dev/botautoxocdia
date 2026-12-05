import asyncio
import random
import string
import io
import os
from datetime import datetime
from PIL import Image
import ddddocr

from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from playwright.async_api import async_playwright

# ================= CẤU HÌNH HỆ THỐNG =================
BOT_TOKEN = "9027845625:AAHOpmd2azCeuVAuBH-ALRvcsgFz4Agiffw"
ADMIN_ID =  9220244280 # Thay bằng Telegram ID của bạn
GAME_URL = "https://play.xocdia88.news"
HEADLESS = False  # Để False để dễ theo dõi & căn chỉnh tọa độ lần đầu

# Khởi tạo OCR giải Captcha
ocr = ddddocr.DdddOcr(show_ad=False)

# ================= QUẢN LÝ TRẠNG THÁI BOT =================
class BotState:
    is_running = False
    is_paused = False
    target_count = 0
    created_count = 0
    created_nicknames = []

state = BotState()

class Form(StatesGroup):
    waiting_for_count = State()

# ================= DỮ LIỆU NGẪU NHIÊN =================
HO_LIST = ["NGUYEN", "TRAN", "LE", "PHAM", "HOANG", "HUYNH", "PHAN", "VU", "VO", "DANG", "BUI", "DO", "HO", "NGO", "DUONG"]
DEM_LIST = ["VAN", "THI", "HUU", "DUC", "MINH", "QUOC", "GIA", "BAO", "NGOC", "ANH", "TUAN", "THANH", "XUAN", "HOANG"]
TEN_LIST = ["LINH", "AN", "BINH", "CUONG", "DUNG", "GIANG", "HA", "HAI", "HIEU", "HOA", "HUNG", "HUY", "KHANH", "KHOA", "LAM", "LONG", "NAM", "PHONG", "PHUC", "QUAN", "SON", "THAO", "TRANG", "TRUNG", "TU", "VIET", "VINH"]
DAU_SO_VN = ["032", "033", "034", "035", "036", "037", "038", "039", "070", "079", "077", "076", "078", "083", "084", "085", "081", "082", "056", "058", "059"]

def gen_random_alnum(min_len: int, max_len: int) -> str:
    length = random.randint(min_len, max_len)
    chars = string.ascii_lowercase + string.digits
    # Đảm bảo bắt đầu bằng chữ cái để tránh lỗi hệ thống game
    first = random.choice(string.ascii_lowercase)
    rest = ''.join(random.choices(chars, k=length - 1))
    return first + rest

def gen_random_phone() -> str:
    prefix = random.choice(DAU_SO_VN)
    suffix = ''.join(random.choices(string.digits, k=7))
    return prefix + suffix

def gen_random_bank_info():
    stk_len = random.randint(9, 12)
    stk = ''.join(random.choices(string.digits, k=stk_len))
    full_name = f"{random.choice(HO_LIST)} {random.choice(DEM_LIST)} {random.choice(TEN_LIST)}"
    return stk, full_name

# ================= XỬ LÝ TƯƠNG TÁC GAME (CANVAS) =================
async def click_ratio(page, rx: float, ry: float, delay: float = 0.8):
    """Click theo tỷ lệ màn hình (0.0 -> 1.0) để tương thích mọi kích thước cửa sổ"""
    viewport = page.viewport_size
    x = int(viewport["width"] * rx)
    y = int(viewport["height"] * ry)
    await page.mouse.click(x, y)
    await asyncio.sleep(delay)

async def type_into_canvas_field(page, rx: float, ry: float, text: str):
    """Click vào ô nhập liệu trên Canvas, xóa cũ và gõ nội dung mới"""
    await click_ratio(page, rx, ry, delay=0.4)
    await page.keyboard.press("Control+A")
    await page.keyboard.press("Backspace")
    await page.keyboard.type(text, delay=50)
    await asyncio.sleep(0.3)

async def solve_captcha_from_screen(page, crop_box_ratio: tuple) -> str:
    """Chụp vùng Captcha trên màn hình và dùng OCR đọc ký tự"""
    viewport = page.viewport_size
    w, h = viewport["width"], viewport["height"]
    screenshot_bytes = await page.screenshot()
    img = Image.open(io.BytesIO(screenshot_bytes))
    
    left = int(w * crop_box_ratio[0])
    top = int(h * crop_box_ratio[1])
    right = int(w * crop_box_ratio[2])
    bottom = int(h * crop_box_ratio[3])
    
    captcha_img = img.crop((left, top, right, bottom))
    buf = io.BytesIO()
    captcha_img.save(buf, format="PNG")
    res = ocr.classification(buf.getvalue())
    # Lọc chỉ giữ chữ và số
    clean_res = ''.join(c for c in res if c.isalnum())
    return clean_res

async def register_single_account(page) -> dict:
    """Thực hiện trọn vẹn quy trình đăng ký & liên kết 1 tài khoản"""
    username = gen_random_alnum(8, 10)
    password = gen_random_alnum(8, 10)
    nickname = gen_random_alnum(7, 10)
    phone = gen_random_phone()
    stk, bank_owner = gen_random_bank_info()
    bank_name = "Ngân hàng ngẫu nhiên (Mục chọn)"

    # 1. Truy cập trang game & chờ load Canvas
    await page.goto(GAME_URL, wait_until="networkidle", timeout=60000)
    await asyncio.sleep(5)

    # 2. Bấm nút ĐĂNG KÝ ở màn hình ngoài
    await click_ratio(page, 0.42, 0.88, delay=1.2)

    # 3. Nhập form Đăng Ký (Ảnh 5)
    await type_into_canvas_field(page, 0.50, 0.23, username)  # Tên Đăng Nhập
    await type_into_canvas_field(page, 0.50, 0.40, password)  # Mật khẩu
    await type_into_canvas_field(page, 0.50, 0.53, password)  # Nhập lại mật khẩu

    # Vòng lặp giải Captcha tối đa 10 lần
    captcha_passed = False
    for attempt in range(10):
        # Vùng ảnh Captcha (khung trắng chữ đen bên phải ô Mã Xác Thực - Ảnh 5)
        captcha_code = await solve_captcha_from_screen(page, (0.58, 0.66, 0.88, 0.77))
        if len(captcha_code) < 3:
            # Bấm nút xoay đổi mã mới (Ảnh 5)
            await click_ratio(page, 0.93, 0.71, delay=1.0)
            continue

        await type_into_canvas_field(page, 0.35, 0.71, captcha_code)
        # Bấm nút ĐĂNG KÝ màu tím (Ảnh 5)
        await click_ratio(page, 0.50, 0.85, delay=2.5)

        # Kiểm tra xem đã chuyển sang popup "Tên Hiển Thị" (Ảnh 1) chưa
        # (Bạn có thể kiểm tra bằng OCR vùng tiêu đề trên cùng xem có chữ "Hiển Thị" không)
        title_check = await solve_captcha_from_screen(page, (0.35, 0.03, 0.65, 0.12))
        if "DangKy" not in title_check and "ĐĂNGKÝ" not in title_check.upper():
            captcha_passed = True
            break
        else:
            # Sai captcha -> Bấm nút xoay làm mới mã
            await click_ratio(page, 0.93, 0.71, delay=1.0)

    if not captcha_passed:
        raise Exception("Không thể vượt qua Captcha sau 10 lần thử.")

    # 4. Nhập Tên Hiển Thị / Tên nhân vật (Ảnh 1)
    await type_into_canvas_field(page, 0.50, 0.57, nickname)
    await click_ratio(page, 0.50, 0.77, delay=2.5)  # Bấm XÁC NHẬN

    # 5. Vào màn hình chính -> Đóng các popup quảng cáo/sự kiện nếu có (dấu X góc trên phải)
    for _ in range(3):
        await click_ratio(page, 0.92, 0.12, delay=0.8)

    # 6. Bấm vào Avatar góc trên trái (Ảnh 2)
    await click_ratio(page, 0.07, 0.08, delay=1.5)

    # 7. Trong bảng Thông Tin Tài Khoản -> Bấm "Hãy kích hoạt SĐT" (Ảnh 3)
    await click_ratio(page, 0.25, 0.75, delay=1.5)

    # 8. Nhập số điện thoại 10 số (đầu 0) -> Bấm KÍCH HOẠT (Ảnh 7)
    await type_into_canvas_field(page, 0.50, 0.52, phone)
    await click_ratio(page, 0.50, 0.72, delay=2.0)

    # Đóng popup kích hoạt SĐT / Thông tin tài khoản nếu chưa tự đóng (dấu X góc trên phải)
    await click_ratio(page, 0.93, 0.10, delay=1.0)
    await click_ratio(page, 0.93, 0.10, delay=1.0)

    # 9. Bấm vào biểu tượng RÚT TIỀN ở thanh trên cùng (Ảnh 6)
    await click_ratio(page, 0.42, 0.07, delay=1.5)

    # 10. Popup CẢNH BÁO -> Nhập "xocdia88.ec" -> Bấm XÁC NHẬN (Ảnh 4)
    await type_into_canvas_field(page, 0.65, 0.67, "xocdia88.ec")
    await click_ratio(page, 0.50, 0.85, delay=1.5)

    # 11. Màn hình liên kết Ngân hàng (Ảnh 8)
    # Bấm dấu chọn ngân hàng
    await click_ratio(page, 0.65, 0.18, delay=1.0)
    # Chọn bừa 1 ngân hàng trong danh sách xổ xuống
    random_bank_y = random.uniform(0.28, 0.65)
    await click_ratio(page, 0.65, random_bank_y, delay=0.8)

    # Nhập Số Tài Khoản (9-12 số)
    await type_into_canvas_field(page, 0.65, 0.33, stk)
    # Nhập Tên Tài Khoản viết hoa không dấu
    await type_into_canvas_field(page, 0.65, 0.48, bank_owner)
    # Bấm nút THÊM
    await click_ratio(page, 0.50, 0.88, delay=2.5)

    return {
        "username": username,
        "password": password,
        "nickname": nickname,
        "phone": phone,
        "bank": bank_name,
        "stk": stk,
        "owner": bank_owner
    }

# ================= LUỒNG CHẠY HÀNG LOẠT =================
async def worker_loop(bot: Bot):
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=HEADLESS)
        
        while state.is_running and state.created_count < state.target_count:
            # Kiểm tra trạng thái Tạm Dừng
            if state.is_paused:
                await asyncio.sleep(2)
                continue

            # Tạo context mới sạch sẽ (không lưu cookie/cache cũ) cho mỗi tài khoản
            context = await browser.new_context(viewport={"width": 1280, "height": 720})
            page = await context.new_page()

            try:
                acc = await register_single_account(page)
                state.created_count += 1
                state.created_nicknames.append(acc["nickname"])

                # Gửi ngay thông tin tài khoản vừa tạo về Admin
                msg = (
                    f"✅ <b>Tài khoản #{state.created_count}/{state.target_count}</b>\n"
                    f"Thông Tin Tài Khoản\n"
                    f"tên dn: <code>{acc['username']}</code>\n"
                    f"Mật Khẩu : <code>{acc['password']}</code>\n"
                    f"Số Điện Thoại : <code>{acc['phone']}</code>\n"
                    f"NH : {acc['bank']}\n"
                    f"STK: <code>{acc['stk']}</code>\n"
                    f"TÊN TÀI KHOẢN: <code>{acc['owner']}</code>"
                )
                await bot.send_message(ADMIN_ID, msg, parse_mode="HTML")

            except Exception as e:
                await bot.send_message(
                    ADMIN_ID,
                    f"⚠️ Lỗi ở lượt tạo thứ {state.created_count + 1}: {str(e)}\nĐang thử lại tài khoản mới..."
                )
            finally:
                await context.close()
                await asyncio.sleep(2)

        await browser.close()

    # Khi hoàn thành đủ số lượng yêu cầu
    if state.created_count >= state.target_count and state.target_count > 0:
        state.is_running = False
        full_nicknames = "\n".join(state.created_nicknames)
        
        # Nếu danh sách dài (ví dụ 200 dòng), gửi cả tin nhắn (nếu <4096 ký tự) hoặc file txt
        if len(full_nicknames) <= 4000:
            await bot.send_message(
                ADMIN_ID,
                f"🎉 <b>ĐÃ HOÀN THÀNH ĐỦ {state.created_count} TÀI KHOẢN!</b>\n"
                f"Danh sách tên nhân vật:\n\n{full_nicknames}",
                parse_mode="HTML"
            )
        else:
            file_bytes = full_nicknames.encode("utf-8")
            doc = types.BufferedInputFile(file_bytes, filename=f"danh_sach_{state.created_count}_nhan_vat.txt")
            await bot.send_document(
                ADMIN_ID,
                document=doc,
                caption=f"🎉 Đã hoàn thành đủ {state.created_count} tài khoản!"
            )

# ================= GIAO DIỆN MENU TELEGRAM BOT =================
def get_main_menu() -> InlineKeyboardMarkup:
    pause_text = "▶️ Tiếp tục chạy" if state.is_paused else "⏸ Tạm dừng"
    buttons = [
        [InlineKeyboardButton(text="🚀 Nhập số lượng & Bắt đầu", callback_data="start_input")],
        [
            InlineKeyboardButton(text=pause_text, callback_data="toggle_pause"),
            InlineKeyboardButton(text="🛑 Dừng hẳn", callback_data="stop_all")
        ],
        [
            InlineKeyboardButton(text="📊 Tiến độ hiện tại", callback_data="status"),
            InlineKeyboardButton(text="📋 Xuất DS Tên Nhân Vật", callback_data="export_nicks")
        ]
    ]
    return InlineKeyboardMarkup(inline_keyboard=buttons)

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

@dp.message(Command("start", "menu"))
async def cmd_start(message: types.Message):
    if message.from_user.id != ADMIN_ID:
        return
    await message.answer(
        "🛠 <b>BẢNG ĐIỀU KHIỂN AUTO ĐĂNG KÝ XOCDIA88</b>\n"
        "Chọn chức năng bên dưới để vận hành:",
        reply_markup=get_main_menu(),
        parse_mode="HTML"
    )

@dp.callback_query(F.data == "start_input")
async def cb_start_input(callback: types.CallbackQuery, state_fsm: FSMContext):
    if callback.from_user.id != ADMIN_ID:
        return
    if state.is_running:
        await callback.answer("Bot đang chạy rồi! Hãy bấm Dừng hẳn nếu muốn tạo đợt mới.", show_alert=True)
        return
    await state_fsm.set_state(Form.waiting_for_count)
    await callback.message.answer("🔢 Nhập số lượng tài khoản cần tạo (ví dụ: <code>200</code>):", parse_mode="HTML")
    await callback.answer()

@dp.message(Form.waiting_for_count)
async def process_count(message: types.Message, state_fsm: FSMContext):
    if message.from_user.id != ADMIN_ID:
        return
    if not message.text.isdigit() or int(message.text) <= 0:
        await message.answer("❌ Vui lòng nhập một số nguyên dương hợp lệ (ví dụ: 50, 200):")
        return

    count = int(message.text)
    await state_fsm.clear()

    state.target_count = count
    state.created_count = 0
    state.created_nicknames = []
    state.is_running = True
    state.is_paused = False

    await message.answer(
        f"🚀 Bắt đầu chạy đăng ký <b>{count}</b> tài khoản...",
        reply_markup=get_main_menu(),
        parse_mode="HTML"
    )
    asyncio.create_task(worker_loop(bot))

@dp.callback_query(F.data == "toggle_pause")
async def cb_toggle_pause(callback: types.CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        return
    if not state.is_running:
        await callback.answer("Bot hiện không chạy!", show_alert=True)
        return
    state.is_paused = not state.is_paused
    status_str = "ĐÃ TẠM DỪNG" if state.is_paused else "ĐÃ TIẾP TỤC CHẠY"
    await callback.message.edit_reply_markup(reply_markup=get_main_menu())
    await callback.answer(status_str)

@dp.callback_query(F.data == "stop_all")
async def cb_stop_all(callback: types.CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        return
    state.is_running = False
    state.is_paused = False
    await callback.message.answer("🛑 Đã gửi lệnh dừng hẳn sau khi hoàn tất lượt hiện tại.")
    await callback.answer()

@dp.callback_query(F.data == "status")
async def cb_status(callback: types.CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        return
    trang_thai = "⏸ Tạm dừng" if state.is_paused else ("🟢 Đang chạy" if state.is_running else "⚪ Đang nghỉ")
    await callback.message.answer(
        f"📊 <b>TRẠNG THÁI HỆ THỐNG</b>\n"
        f"- Trạng thái: {trang_thai}\n"
        f"- Tiến độ: <b>{state.created_count}/{state.target_count}</b> tài khoản",
        reply_markup=get_main_menu(),
        parse_mode="HTML"
    )
    await callback.answer()

@dp.callback_query(F.data == "export_nicks")
async def cb_export_nicks(callback: types.CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        return
    if not state.created_nicknames:
        await callback.answer("Chưa có tên nhân vật nào được tạo!", show_alert=True)
        return
    text_out = "\n".join(state.created_nicknames)
    await callback.message.answer(f"📋 Danh sách hiện có ({len(state.created_nicknames)}):\n\n{text_out}")
    await callback.answer()

async def main():
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
