import asyncio
import random
import string
import io
import os
from PIL import Image
import ddddocr

from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from playwright.async_api import async_playwright

# ================= CẤU HÌNH HỆ THỐNG =================
BOT_TOKEN = os.getenv("BOT_TOKEN") or "9027845625:AAHOpmd2azCeuVAuBH-ALRvcsgFz4Agiffw"
ADMIN_ID = int(os.getenv("ADMIN_ID") or "9220244280")
GAME_URL = "https://play.xocdia88.news"
# Tự động dùng headless nếu chạy trên server/container không có DISPLAY
HEADLESS = os.getenv("HEADLESS", "true").lower() == "true"

ocr = ddddocr.DdddOcr(show_ad=False)

# ================= QUẢN LÝ TRẠNG THÁI BOT =================
class BotState:
    is_running = False
    is_paused = False
    target_count = 0
    created_count = 0
    created_nicknames = []

bot_state = BotState()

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
    viewport = page.viewport_size
    x = int(viewport["width"] * rx)
    y = int(viewport["height"] * ry)
    await page.mouse.click(x, y)
    await asyncio.sleep(delay)

async def type_into_canvas_field(page, rx: float, ry: float, text: str):
    await click_ratio(page, rx, ry, delay=0.4)
    await page.keyboard.press("Control+A")
    await page.keyboard.press("Backspace")
    await page.keyboard.type(text, delay=50)
    await asyncio.sleep(0.3)

async def solve_captcha_from_screen(page, crop_box_ratio: tuple) -> str:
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
    return ''.join(c for c in res if c.isalnum())

async def register_single_account(page) -> dict:
    username = gen_random_alnum(8, 10)
    password = gen_random_alnum(8, 10)
    nickname = gen_random_alnum(7, 10)
    phone = gen_random_phone()
    stk, bank_owner = gen_random_bank_info()
    bank_name = "Ngân hàng ngẫu nhiên (Mục chọn)"

    await page.goto(GAME_URL, wait_until="networkidle", timeout=60000)
    await asyncio.sleep(5)

    await click_ratio(page, 0.42, 0.88, delay=1.2)
    await type_into_canvas_field(page, 0.50, 0.23, username)
    await type_into_canvas_field(page, 0.50, 0.40, password)
    await type_into_canvas_field(page, 0.50, 0.53, password)

    captcha_passed = False
    for _ in range(10):
        captcha_code = await solve_captcha_from_screen(page, (0.58, 0.66, 0.88, 0.77))
        if len(captcha_code) < 3:
            await click_ratio(page, 0.93, 0.71, delay=1.0)
            continue

        await type_into_canvas_field(page, 0.35, 0.71, captcha_code)
        await click_ratio(page, 0.50, 0.85, delay=2.5)

        title_check = await solve_captcha_from_screen(page, (0.35, 0.03, 0.65, 0.12))
        if "DangKy" not in title_check and "ĐĂNGKÝ" not in title_check.upper():
            captcha_passed = True
            break
        else:
            await click_ratio(page, 0.93, 0.71, delay=1.0)

    if not captcha_passed:
        raise Exception("Không thể vượt qua Captcha sau 10 lần thử.")

    await type_into_canvas_field(page, 0.50, 0.57, nickname)
    await click_ratio(page, 0.50, 0.77, delay=2.5)

    for _ in range(3):
        await click_ratio(page, 0.92, 0.12, delay=0.8)

    await click_ratio(page, 0.07, 0.08, delay=1.5)
    await click_ratio(page, 0.25, 0.75, delay=1.5)

    await type_into_canvas_field(page, 0.50, 0.52, phone)
    await click_ratio(page, 0.50, 0.72, delay=2.0)

    await click_ratio(page, 0.93, 0.10, delay=1.0)
    await click_ratio(page, 0.93, 0.10, delay=1.0)

    await click_ratio(page, 0.42, 0.07, delay=1.5)
    await type_into_canvas_field(page, 0.65, 0.67, "xocdia88.ec")
    await click_ratio(page, 0.50, 0.85, delay=1.5)

    await click_ratio(page, 0.65, 0.18, delay=1.0)
    random_bank_y = random.uniform(0.28, 0.65)
    await click_ratio(page, 0.65, random_bank_y, delay=0.8)

    await type_into_canvas_field(page, 0.65, 0.33, stk)
    await type_into_canvas_field(page, 0.65, 0.48, bank_owner)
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
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(
                headless=HEADLESS,
                args=["--no-sandbox", "--disable-dev-shm-usage"]
            )

            while bot_state.is_running and bot_state.created_count < bot_state.target_count:
                if bot_state.is_paused:
                    await asyncio.sleep(2)
                    continue

                context = await browser.new_context(viewport={"width": 1280, "height": 720})
                page = await context.new_page()

                try:
                    acc = await register_single_account(page)
                    bot_state.created_count += 1
                    bot_state.created_nicknames.append(acc["nickname"])

                    msg = (
                        f"✅ <b>Tài khoản #{bot_state.created_count}/{bot_state.target_count}</b>\n"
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
                        f"⚠️ Lỗi ở lượt tạo thứ {bot_state.created_count + 1}: {str(e)}\nĐang thử lại tài khoản mới..."
                    )
                finally:
                    await context.close()
                    await asyncio.sleep(2)

            await browser.close()

    except Exception as fatal_err:
        await bot.send_message(
            ADMIN_ID,
            f"❌ Lỗi khởi chạy trình duyệt/luồng: <code>{str(fatal_err)}</code>",
            parse_mode="HTML"
        )
    finally:
        if bot_state.created_count >= bot_state.target_count and bot_state.target_count > 0:
            bot_state.is_running = False
            full_nicknames = "\n".join(bot_state.created_nicknames)
            if len(full_nicknames) <= 4000:
                await bot.send_message(
                    ADMIN_ID,
                    f"🎉 <b>ĐÃ HOÀN THÀNH ĐỦ {bot_state.created_count} TÀI KHOẢN!</b>\n"
                    f"Danh sách tên nhân vật:\n\n{full_nicknames}",
                    parse_mode="HTML"
                )
            else:
                file_bytes = full_nicknames.encode("utf-8")
                doc = types.BufferedInputFile(file_bytes, filename=f"danh_sach_{bot_state.created_count}_nhan_vat.txt")
                await bot.send_document(
                    ADMIN_ID,
                    document=doc,
                    caption=f"🎉 Đã hoàn thành đủ {bot_state.created_count} tài khoản!"
                )
        elif not bot_state.is_running:
            pass
        else:
            bot_state.is_running = False

# ================= GIAO DIỆN MENU TELEGRAM BOT =================
def get_main_menu() -> InlineKeyboardMarkup:
    pause_text = "▶️ Tiếp tục chạy" if bot_state.is_paused else "⏸ Tạm dừng"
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
dp = Dispatcher(storage=MemoryStorage())

@dp.message(Command("start", "menu"))
async def cmd_start(message: types.Message, state: FSMContext):
    if message.from_user.id != ADMIN_ID:
        return
    await state.clear()
    await message.answer(
        "🛠 <b>BẢNG ĐIỀU KHIỂN AUTO ĐĂNG KÝ XOCDIA88</b>\n"
        "Chọn chức năng bên dưới để vận hành:",
        reply_markup=get_main_menu(),
        parse_mode="HTML"
    )

@dp.callback_query(F.data == "start_input")
async def cb_start_input(callback: types.CallbackQuery, state: FSMContext):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Không có quyền!", show_alert=True)
        return
    if bot_state.is_running:
        await callback.answer("Bot đang chạy rồi! Hãy bấm Dừng hẳn nếu muốn tạo đợt mới.", show_alert=True)
        return
    await state.set_state(Form.waiting_for_count)
    await callback.answer("Hãy nhập số lượng tài khoản")
    await callback.message.answer(
        "🔢 Nhập số lượng tài khoản cần tạo (ví dụ: <code>200</code>):",
        parse_mode="HTML"
    )

@dp.message(Form.waiting_for_count)
async def process_count(message: types.Message, state: FSMContext):
    if message.from_user.id != ADMIN_ID:
        return
    text = (message.text or "").strip()
    if not text.isdigit() or int(text) <= 0:
        await message.answer("❌ Vui lòng nhập một số nguyên dương hợp lệ (ví dụ: 50, 200):")
        return

    count = int(text)
    await state.clear()

    bot_state.target_count = count
    bot_state.created_count = 0
    bot_state.created_nicknames = []
    bot_state.is_running = True
    bot_state.is_paused = False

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
    if not bot_state.is_running:
        await callback.answer("Bot hiện không chạy!", show_alert=True)
        return
    bot_state.is_paused = not bot_state.is_paused
    status_str = "ĐÃ TẠM DỪNG" if bot_state.is_paused else "ĐÃ TIẾP TỤC CHẠY"
    await callback.message.edit_reply_markup(reply_markup=get_main_menu())
    await callback.answer(status_str)

@dp.callback_query(F.data == "stop_all")
async def cb_stop_all(callback: types.CallbackQuery, state: FSMContext):
    if callback.from_user.id != ADMIN_ID:
        return
    await state.clear()
    bot_state.is_running = False
    bot_state.is_paused = False
    await callback.message.answer("🛑 Đã gửi lệnh dừng hẳn sau khi hoàn tất lượt hiện tại.")
    await callback.answer()

@dp.callback_query(F.data == "status")
async def cb_status(callback: types.CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        return
    trang_thai = "⏸ Tạm dừng" if bot_state.is_paused else ("🟢 Đang chạy" if bot_state.is_running else "⚪ Đang nghỉ")
    await callback.message.answer(
        f"📊 <b>TRẠNG THÁI HỆ THỐNG</b>\n"
        f"- Trạng thái: {trang_thai}\n"
        f"- Tiến độ: <b>{bot_state.created_count}/{bot_state.target_count}</b> tài khoản",
        reply_markup=get_main_menu(),
        parse_mode="HTML"
    )
    await callback.answer()

@dp.callback_query(F.data == "export_nicks")
async def cb_export_nicks(callback: types.CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        return
    if not bot_state.created_nicknames:
        await callback.answer("Chưa có tên nhân vật nào được tạo!", show_alert=True)
        return
    text_out = "\n".join(bot_state.created_nicknames)
    await callback.message.answer(f"📋 Danh sách hiện có ({len(bot_state.created_nicknames)}):\n\n{text_out}")
    await callback.answer()

async def main():
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
