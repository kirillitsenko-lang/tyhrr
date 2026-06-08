import asyncio
import os
import logging
import json
import sqlite3
from datetime import datetime, timedelta

from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart, Command, StateFilter
from aiogram.types import (
    Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
)
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from dotenv import load_dotenv

load_dotenv()
BOT_TOKEN = os.getenv("BOT_TOKEN", "8932642480:AAF9gVo5_z1Y-kLRi1PAfe4XIOPFMfeslaE")
GROUP_CONNECT = -5149368745
GROUP_SHIFT = -5033200090
MANAGER_ID = 5538506747

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

bot = Bot(token=BOT_TOKEN)
storage = MemoryStorage()
dp = Dispatcher(storage=storage)

DB_FILE = "bot_v2.db"

def init_db():
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute('''
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            phone TEXT,
            status TEXT DEFAULT 'new',
            full_name TEXT,
            reg_date TEXT,
            blocked INTEGER DEFAULT 0
        )
    ''')
    cur.execute('''
        CREATE TABLE IF NOT EXISTS connection_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            req_type TEXT,
            data TEXT,
            status TEXT DEFAULT 'pending',
            created_at TEXT
        )
    ''')
    cur.execute('''
        CREATE TABLE IF NOT EXISTS shift_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            shift_data TEXT,
            status TEXT DEFAULT 'pending',
            created_at TEXT,
            bonus_code TEXT
        )
    ''')
    cur.execute('''
        CREATE TABLE IF NOT EXISTS daily_stats (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date TEXT,
            new_requests INTEGER,
            approved_requests INTEGER,
            rejected_requests INTEGER,
            shifts_activated INTEGER,
            shifts_rejected INTEGER
        )
    ''')
    conn.commit()
    conn.close()

init_db()

def get_user(user_id: int):
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute("SELECT phone, status, full_name, blocked FROM users WHERE user_id = ?", (user_id,))
    row = cur.fetchone()
    conn.close()
    if row:
        return {"phone": row[0], "status": row[1], "full_name": row[2], "blocked": row[3]}
    return None

def get_user_by_phone(phone: str):
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute("SELECT user_id, phone, status, full_name, blocked FROM users WHERE phone = ?", (phone,))
    row = cur.fetchone()
    conn.close()
    if row:
        return {"user_id": row[0], "phone": row[1], "status": row[2], "full_name": row[3], "blocked": row[4]}
    return None

def set_user_status(user_id: int, status: str):
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute("UPDATE users SET status = ? WHERE user_id = ?", (status, user_id))
    conn.commit()
    conn.close()

def set_user_blocked(user_id: int, blocked: int):
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute("UPDATE users SET blocked = ? WHERE user_id = ?", (blocked, user_id))
    conn.commit()
    conn.close()

def save_user(user_id: int, full_name: str, phone: str = None):
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute(
        "INSERT OR REPLACE INTO users (user_id, phone, status, full_name, reg_date, blocked) VALUES (?, ?, ?, ?, ?, ?)",
        (user_id, phone, 'new', full_name, datetime.now().isoformat(), 0)
    )
    conn.commit()
    conn.close()

def update_user_phone(user_id: int, phone: str):
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute("UPDATE users SET phone = ? WHERE user_id = ?", (phone, user_id))
    conn.commit()
    conn.close()

def save_connection_request(user_id: int, req_type: str, data: dict) -> int:
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO connection_requests (user_id, req_type, data, status, created_at) VALUES (?, ?, ?, ?, ?)",
        (user_id, req_type, json.dumps(data, ensure_ascii=False), 'pending', datetime.now().isoformat())
    )
    req_id = cur.lastrowid
    conn.commit()
    conn.close()
    return req_id

def save_shift_request(user_id: int, shift_data: dict, bonus_code: str = None) -> int:
    # Защита: не сохранять заявки от бота
    if user_id == bot.id:
        logger.warning(f"Попытка сохранить заявку от бота (ID={user_id}), отклонено")
        return -1
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO shift_requests (user_id, shift_data, status, created_at, bonus_code) VALUES (?, ?, ?, ?, ?)",
        (user_id, json.dumps(shift_data, ensure_ascii=False), 'pending', datetime.now().isoformat(), bonus_code)
    )
    req_id = cur.lastrowid
    conn.commit()
    conn.close()
    return req_id

def update_connection_request_status(req_id: int, status: str):
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute("UPDATE connection_requests SET status = ? WHERE id = ?", (status, req_id))
    conn.commit()
    conn.close()

def update_shift_request_status(req_id: int, status: str):
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute("UPDATE shift_requests SET status = ? WHERE id = ?", (status, req_id))
    conn.commit()
    conn.close()

def get_pending_connection_request(user_id: int):
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute("SELECT id, req_type, data, status FROM connection_requests WHERE user_id = ? AND status = 'pending' ORDER BY created_at DESC LIMIT 1", (user_id,))
    row = cur.fetchone()
    conn.close()
    if row:
        return {"id": row[0], "type": row[1], "data": json.loads(row[2]), "status": row[3]}
    return None

def get_user_shift_history(user_id: int, limit: int = 10):
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute("SELECT id, shift_data, status, created_at FROM shift_requests WHERE user_id = ? ORDER BY created_at DESC LIMIT ?", (user_id, limit))
    rows = cur.fetchall()
    conn.close()
    history = []
    for row in rows:
        shift = json.loads(row[1])
        history.append({
            "id": row[0],
            "date": shift.get("date"),
            "start_time": shift.get("start_time"),
            "duration": shift.get("duration"),
            "status": row[2],
            "created_at": row[3]
        })
    return history

def get_daily_stats():
    today = datetime.now().strftime("%Y-%m-%d")
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM connection_requests WHERE DATE(created_at) = ? AND status = 'pending'", (today,))
    new_conn = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM connection_requests WHERE DATE(created_at) = ? AND status = 'approved'", (today,))
    approved_conn = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM connection_requests WHERE DATE(created_at) = ? AND status = 'rejected'", (today,))
    rejected_conn = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM shift_requests WHERE DATE(created_at) = ? AND status = 'approved'", (today,))
    shifts_approved = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM shift_requests WHERE DATE(created_at) = ? AND status = 'rejected'", (today,))
    shifts_rejected = cur.fetchone()[0]
    conn.close()
    return {
        "date": today,
        "new_requests": new_conn,
        "approved_requests": approved_conn,
        "rejected_requests": rejected_conn,
        "shifts_activated": shifts_approved,
        "shifts_rejected": shifts_rejected
    }

def record_daily_stats():
    stats = get_daily_stats()
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute("INSERT INTO daily_stats (date, new_requests, approved_requests, rejected_requests, shifts_activated, shifts_rejected) VALUES (?, ?, ?, ?, ?, ?)",
                (stats["date"], stats["new_requests"], stats["approved_requests"], stats["rejected_requests"], stats["shifts_activated"], stats["shifts_rejected"]))
    conn.commit()
    conn.close()

# --- Клавиатуры ---
def get_main_keyboard(status: str):
    common = [
        [InlineKeyboardButton(text="🚗 Взять авто в аренду", callback_data="rent_car")],
        [InlineKeyboardButton(text="🔍 Авто-экспертиза", callback_data="car_expertise")],
        [InlineKeyboardButton(text="📈 Поднять год авто/стаж водителя", callback_data="upgrade_car_stazh")],
        [InlineKeyboardButton(text="📞 Связь с менеджером", callback_data="contact_manager")]
    ]
    if status == 'connected':
        return InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="📅 Записаться на смену", callback_data="new_shift")],
            [InlineKeyboardButton(text="📋 История заявок", callback_data="history_shifts")],
            [InlineKeyboardButton(text="👤 Мои данные", callback_data="my_data")],
            *common
        ])
    elif status == 'pending_connection':
        return InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="⏳ Заявка рассматривается", callback_data="pending_info")],
            [InlineKeyboardButton(text="📋 История заявок", callback_data="history_shifts")],
            [InlineKeyboardButton(text="👤 Мои данные", callback_data="my_data")],
            *common
        ])
    else:
        return InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🔌 Подключиться к парку", callback_data="connect_park")],
            [InlineKeyboardButton(text="✅ Уже подключен к парку", callback_data="connect_type_already")],
            [InlineKeyboardButton(text="📋 История заявок", callback_data="history_shifts")],
            [InlineKeyboardButton(text="👤 Мои данные", callback_data="my_data")],
            *common
        ])

def get_connect_type_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📄 Подключиться по СМЗ", callback_data="connect_type_smz")],
        [InlineKeyboardButton(text="🏢 ИП", callback_data="connect_type_ip")],
        [InlineKeyboardButton(text="👔 Парковый сотрудник", callback_data="connect_type_park_employee")]
    ])

def get_connection_buttons(req_id: int):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Водитель подключен", callback_data=f"conn_approve_{req_id}")],
        [InlineKeyboardButton(text="❌ Водителю отказано", callback_data=f"conn_reject_{req_id}")]
    ])

def get_shift_buttons(req_id: int):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Активировать смену", callback_data=f"shift_approve_{req_id}")],
        [InlineKeyboardButton(text="❌ Отказать в активации", callback_data=f"shift_reject_{req_id}")]
    ])

def get_bonus_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="⏭ Пропустить", callback_data="skip_bonus")]
    ])

async def show_contact(message: Message):
    await message.answer(
        "📞 Свяжитесь с менеджером по этому вопросу:\n\n"
        "👤 @GDKmenager\n"
        "📱 +7 999 544 4346 (Telegram)\n\n"
        "Напишите в личные сообщения, мы поможем."
    )

# --- FSM состояния ---
class ConnectForm(StatesGroup):
    req_type = State()
    full_name = State()
    passport_text = State()
    passport_photo = State()
    license_text = State()
    license_photo = State()
    sts_text = State()
    sts_photo = State()
    inn = State()
    snils = State()
    email = State()
    phone = State()
    full_name_already = State()
    phone_already = State()

class ShiftForm(StatesGroup):
    city = State()
    date = State()
    start_time = State()
    duration = State()
    phone = State()
    bonus_code = State()

# --- Вспомогательная функция для напоминаний ---
async def schedule_reminders(user_id: int, shift_date: str, shift_start: str):
    try:
        start_dt = datetime.strptime(f"{shift_date} {shift_start}", "%d.%m.%Y %H:%M")
        now = datetime.now()
        delta_1h = (start_dt - timedelta(hours=1)) - now
        delta_15m = (start_dt - timedelta(minutes=15)) - now

        async def send_reminder(seconds: float, text: str):
            await asyncio.sleep(seconds)
            conn = sqlite3.connect(DB_FILE)
            cur = conn.cursor()
            cur.execute("SELECT status FROM shift_requests WHERE user_id = ? AND shift_data LIKE ? AND status = 'approved' ORDER BY created_at DESC LIMIT 1",
                        (user_id, f'%"{shift_date}"%'))
            row = cur.fetchone()
            conn.close()
            if row:
                await bot.send_message(user_id, text)

        if delta_1h.total_seconds() > 0:
            asyncio.create_task(send_reminder(delta_1h.total_seconds(),
                f"⏰ Напоминание: ваша смена начнётся через 1 час!\n📅 {shift_date} в {shift_start}"))
        if delta_15m.total_seconds() > 0:
            asyncio.create_task(send_reminder(delta_15m.total_seconds(),
                f"⚠️ Напоминание: ваша смена начнётся через 15 минут!\n📅 {shift_date} в {shift_start}"))
    except Exception as e:
        logger.error(f"Ошибка планирования напоминаний: {e}")

# --- Обработчики команд и кнопок ---
@dp.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext):
    await state.clear()
    user_id = message.from_user.id
    if user_id == bot.id:
        await message.answer("Бот не может использовать сам себя.")
        return
    user = get_user(user_id)
    if not user:
        save_user(user_id, message.from_user.full_name)
        user = get_user(user_id)
    if user.get("blocked", 0) == 1:
        await message.answer("🚫 Ваш доступ заблокирован. Обратитесь к менеджеру.")
        return
    await show_main_menu(message, user)

async def show_main_menu(message: Message, user: dict):
    status = user.get("status", "new")
    if status == "connected":
        await message.answer(
            "✅ Вы подключены к парку. Можете записываться на смены.\n\n"
            "📌 Напоминание: заявки на смены обрабатываются в течение 30 минут с 8:00 до 22:00 по МСК. Планируйте смену заранее!",
            reply_markup=get_main_keyboard("connected")
        )
    elif status == "pending_connection":
        await message.answer(
            "⏳ Ваша заявка на подключение рассматривается.\nСообщение подтверждения придет в этот чат.",
            reply_markup=get_main_keyboard("pending_connection")
        )
    else:
        await message.answer(
            "🚕 Добро пожаловать!\n\n"
            "Чтобы начать работу, нужно подключиться к нашему парку.\n"
            "Нажмите кнопку ниже и заполните анкету.\n\n"
            "Если вы уже подключены к парку, нажмите «✅ Уже подключен к парку» и пройдите проверку.",
            reply_markup=get_main_keyboard("new")
        )

# --- Мои данные ---
@dp.callback_query(F.data == "my_data")
async def my_data(callback: CallbackQuery):
    user = get_user(callback.from_user.id)
    if not user:
        await callback.answer("Ошибка")
        return
    text = f"👤 Ваши данные:\n\n📝 Имя: {user['full_name']}\n📞 Телефон: {user.get('phone') or 'не указан'}"
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✏️ Редактировать телефон", callback_data="edit_phone")]
    ])
    await callback.message.answer(text, reply_markup=kb)
    await callback.answer()
    await callback.message.delete_reply_markup()

@dp.callback_query(F.data == "edit_phone")
async def edit_phone(callback: CallbackQuery, state: FSMContext):
    await state.set_state("waiting_phone_edit")
    await callback.message.answer("Введите ваш новый контактный номер телефона (с +7):")
    await callback.answer()

@dp.message(StateFilter("waiting_phone_edit"))
async def process_phone_edit(message: Message, state: FSMContext):
    phone = message.text.strip()
    if not phone.startswith("+7") and not phone.startswith("8"):
        await message.answer("Номер должен начинаться с +7 или 8. Попробуйте ещё раз.")
        return
    update_user_phone(message.from_user.id, phone)
    await state.clear()
    await message.answer("✅ Телефон обновлён.")

# --- Прочие кнопки ---
@dp.callback_query(F.data == "rent_car")
async def rent_car(callback: CallbackQuery):
    await callback.answer()
    await show_contact(callback.message)
    await callback.message.delete_reply_markup()

@dp.callback_query(F.data == "car_expertise")
async def car_expertise(callback: CallbackQuery):
    await callback.answer()
    await show_contact(callback.message)
    await callback.message.delete_reply_markup()

@dp.callback_query(F.data == "contact_manager")
async def contact_manager(callback: CallbackQuery):
    await callback.answer()
    await show_contact(callback.message)
    await callback.message.delete_reply_markup()

@dp.callback_query(F.data == "upgrade_car_stazh")
async def upgrade_car_stazh(callback: CallbackQuery):
    await callback.answer()
    await show_contact(callback.message)
    await callback.message.delete_reply_markup()

# --- История заявок ---
@dp.callback_query(F.data == "history_shifts")
async def history_shifts(callback: CallbackQuery):
    user_id = callback.from_user.id
    if user_id == bot.id:
        await callback.answer()
        return
    history = get_user_shift_history(user_id)
    if not history:
        await callback.message.answer("📭 У вас пока нет заявок на смены.")
    else:
        text = "📋 Ваши заявки на смены (последние 10):\n\n"
        for h in history:
            emoji = "✅" if h["status"] == "approved" else "⏳" if h["status"] == "pending" else "❌"
            text += f"{emoji} {h['date']} {h['start_time']} ({h['duration']} ч) — {h['status']}\n"
        await callback.message.answer(text)
    await callback.answer()
    await callback.message.delete_reply_markup()

# --- Заявка на подключение: выбор типа ---
@dp.callback_query(F.data == "connect_park")
async def connect_park(callback: CallbackQuery, state: FSMContext):
    user = get_user(callback.from_user.id)
    if user.get("status") == "connected":
        await callback.answer("Вы уже подключены!")
        return
    if user.get("status") == "pending_connection":
        await callback.answer("У вас уже есть активная заявка.")
        return
    await callback.message.answer("Выберите тип подключения:", reply_markup=get_connect_type_keyboard())
    await callback.answer()

@dp.callback_query(F.data == "connect_type_already")
async def already_connect(callback: CallbackQuery, state: FSMContext):
    user = get_user(callback.from_user.id)
    if user.get("status") == "connected":
        await callback.answer("Вы уже подключены!")
        return
    if user.get("status") == "pending_connection":
        await callback.answer("У вас уже есть активная заявка.")
        return
    await state.update_data(req_type="already_connected")
    await callback.message.answer("📝 Введите ваше ФИО полностью (как в паспорте):")
    await state.set_state(ConnectForm.full_name_already)
    await callback.answer()

@dp.callback_query(F.data.startswith("connect_type_"))
async def connect_type_selected(callback: CallbackQuery, state: FSMContext):
    type_map = {
        "connect_type_smz": "smz",
        "connect_type_ip": "ip",
        "connect_type_park_employee": "park_employee"
    }
    req_type = type_map.get(callback.data)
    if not req_type:
        return
    await state.update_data(req_type=req_type)
    await callback.message.answer("📝 Введите ваше ФИО полностью (как в паспорте):\nПример: Иванов Иван Иванович")
    await state.set_state(ConnectForm.full_name)
    await callback.answer()

# --- Анкета для обычных типов подключения ---
@dp.message(ConnectForm.full_name)
async def process_full_name(message: Message, state: FSMContext):
    await state.update_data(full_name=message.text)
    save_user(message.from_user.id, message.text, None)
    await message.answer("📄 Введите паспортные данные (серия и номер):\nПример: 4510 123456")
    await state.set_state(ConnectForm.passport_text)

@dp.message(ConnectForm.passport_text)
async def process_passport_text(message: Message, state: FSMContext):
    await state.update_data(passport_text=message.text)
    await message.answer(
        "📸 Теперь отправьте фото 2-3 страницы паспорта (с данными и пропиской).\n"
        "Если нет постоянной прописки, отправьте фото временной регистрации.\n"
        "Можно отправить несколько фото. После отправки всех фото нажмите /next"
    )
    await state.set_state(ConnectForm.passport_photo)

@dp.message(ConnectForm.passport_photo, F.photo)
async def process_passport_photo(message: Message, state: FSMContext):
    data = await state.get_data()
    photos = data.get("passport_photos", [])
    photos.append(message.photo[-1].file_id)
    await state.update_data(passport_photos=photos)
    await message.answer("✅ Фото паспорта принято. Отправьте ещё или /next")

@dp.message(Command("next"), StateFilter(ConnectForm.passport_photo))
async def next_from_passport_photo(message: Message, state: FSMContext):
    data = await state.get_data()
    if not data.get("passport_photos"):
        await message.answer("Отправьте хотя бы одно фото паспорта.")
        return
    await message.answer("🚗 Введите данные водительского удостоверения (серия и номер):\nПример: 99 22 123456")
    await state.set_state(ConnectForm.license_text)

@dp.message(ConnectForm.license_text)
async def process_license_text(message: Message, state: FSMContext):
    await state.update_data(license_text=message.text)
    await message.answer(
        "📸 Отправьте фото водительского удостоверения с двух сторон (лицевая и оборотная).\n"
        "Можно отправить несколько фото. После отправки всех фото нажмите /next"
    )
    await state.set_state(ConnectForm.license_photo)

@dp.message(ConnectForm.license_photo, F.photo)
async def process_license_photo(message: Message, state: FSMContext):
    data = await state.get_data()
    photos = data.get("license_photos", [])
    photos.append(message.photo[-1].file_id)
    await state.update_data(license_photos=photos)
    await message.answer("✅ Фото прав принято. Отправьте ещё или /next")

@dp.message(Command("next"), StateFilter(ConnectForm.license_photo))
async def next_from_license_photo(message: Message, state: FSMContext):
    data = await state.get_data()
    if not data.get("license_photos"):
        await message.answer("Отправьте хотя бы одно фото прав.")
        return
    await message.answer("📑 Введите данные СТС (свидетельство о регистрации ТС) серия и номер:\nПример: 77 44 123456")
    await state.set_state(ConnectForm.sts_text)

@dp.message(ConnectForm.sts_text)
async def process_sts_text(message: Message, state: FSMContext):
    await state.update_data(sts_text=message.text)
    await message.answer(
        "📸 Отправьте фото СТС с двух сторон (лицевая и оборотная).\n"
        "Можно отправить несколько фото. После отправки всех фото нажмите /next"
    )
    await state.set_state(ConnectForm.sts_photo)

@dp.message(ConnectForm.sts_photo, F.photo)
async def process_sts_photo(message: Message, state: FSMContext):
    data = await state.get_data()
    photos = data.get("sts_photos", [])
    photos.append(message.photo[-1].file_id)
    await state.update_data(sts_photos=photos)
    await message.answer("✅ Фото СТС принято. Отправьте ещё или /next")

@dp.message(Command("next"), StateFilter(ConnectForm.sts_photo))
async def next_from_sts_photo(message: Message, state: FSMContext):
    data = await state.get_data()
    if not data.get("sts_photos"):
        await message.answer("Отправьте хотя бы одно фото СТС.")
        return
    await message.answer("🔢 Введите ваш ИНН (12 цифр):\nПример: 123456789012")
    await state.set_state(ConnectForm.inn)

@dp.message(ConnectForm.inn)
async def process_inn(message: Message, state: FSMContext):
    await state.update_data(inn=message.text)
    req_type = (await state.get_data()).get("req_type")
    if req_type == "smz":
        await message.answer("🆔 Введите СНИЛС (пример: 123-456-789 01)")
        await state.set_state(ConnectForm.snils)
    else:
        await message.answer("📧 Введите ваш e-mail (для связи):\nПример: ivanov@mail.ru")
        await state.set_state(ConnectForm.email)

@dp.message(ConnectForm.snils)
async def process_snils(message: Message, state: FSMContext):
    await state.update_data(snils=message.text)
    await message.answer("📧 Введите ваш e-mail (для связи):\nПример: ivanov@mail.ru")
    await state.set_state(ConnectForm.email)

@dp.message(ConnectForm.email)
async def process_email(message: Message, state: FSMContext):
    await state.update_data(email=message.text)
    await message.answer("📞 Введите ваш контактный номер телефона (с +7):\nПример: +79123456789")
    await state.set_state(ConnectForm.phone)

# --- Финальная отправка заявки на подключение ---
@dp.message(ConnectForm.phone)
async def process_phone(message: Message, state: FSMContext):
    await state.update_data(phone=message.text)
    update_user_phone(message.from_user.id, message.text)
    data = await state.get_data()
    req_type = data.get("req_type")
    text = f"📋 НОВАЯ ЗАЯВКА НА ПОДКЛЮЧЕНИЕ\n\n"
    text += f"👤 Пользователь: @{message.from_user.username or 'нет'} (ID: {message.from_user.id})\n"
    text += f"🔹 Тип: {req_type.upper()}\n\n"
    text += "Предоставленные данные:\n"
    text += f"📝 ФИО: {data.get('full_name')}\n"
    text += f"📄 Паспорт: {data.get('passport_text')}\n"
    text += f"🚗 ВУ: {data.get('license_text')}\n"
    text += f"📑 СТС: {data.get('sts_text')}\n"
    text += f"🔢 ИНН: {data.get('inn')}\n"
    if req_type == "smz":
        text += f"🆔 СНИЛС: {data.get('snils')}\n"
    text += f"📧 E-mail: {data.get('email')}\n"
    text += f"📞 Телефон: {data.get('phone')}\n"
    request_data = {
        "full_name": data.get('full_name'),
        "passport_text": data.get('passport_text'),
        "passport_photos": data.get("passport_photos", []),
        "license_text": data.get('license_text'),
        "license_photos": data.get("license_photos", []),
        "sts_text": data.get('sts_text'),
        "sts_photos": data.get("sts_photos", []),
        "inn": data.get('inn'),
        "snils": data.get('snils'),
        "email": data.get('email'),
        "phone": data.get('phone'),
        "req_type": req_type
    }
    req_id = save_connection_request(message.from_user.id, req_type, request_data)
    try:
        await bot.send_message(GROUP_CONNECT, text, reply_markup=get_connection_buttons(req_id))
        for i, fid in enumerate(data.get("passport_photos", [])):
            await bot.send_photo(GROUP_CONNECT, fid, caption=f"📄 Паспорт фото {i+1}")
        for i, fid in enumerate(data.get("license_photos", [])):
            await bot.send_photo(GROUP_CONNECT, fid, caption=f"🚗 Права фото {i+1}")
        for i, fid in enumerate(data.get("sts_photos", [])):
            await bot.send_photo(GROUP_CONNECT, fid, caption=f"📑 СТС фото {i+1}")
        logger.info(f"Заявка от {message.from_user.id} отправлена")
        await message.answer(
            "✅ Заявка отправлена.\n\n"
            "Менеджер рассмотрит её в ближайшее время.\n"
            "Сообщение подтверждения придет в этот чат."
        )
        set_user_status(message.from_user.id, "pending_connection")
    except Exception as e:
        logger.error(f"Ошибка: {e}")
        await message.answer("❌ Ошибка при отправке заявки. Попробуйте позже.")
    await state.clear()

# --- Обработчик "Уже подключен к парку" ---
@dp.message(ConnectForm.full_name_already)
async def already_fullname(message: Message, state: FSMContext):
    await state.update_data(full_name=message.text)
    save_user(message.from_user.id, message.text, None)
    await message.answer("📞 Введите ваш контактный номер телефона (с +7):")
    await state.set_state(ConnectForm.phone_already)

@dp.message(ConnectForm.phone_already)
async def already_phone_final(message: Message, state: FSMContext):
    await state.update_data(phone=message.text)
    update_user_phone(message.from_user.id, message.text)
    data = await state.get_data()
    text = f"📋 ЗАЯВКА НА ПОДКЛЮЧЕНИЕ (УЖЕ ПОДКЛЮЧЁН)\n\n"
    text += f"👤 Пользователь: @{message.from_user.username or 'нет'} (ID: {message.from_user.id})\n"
    text += f"📝 ФИО: {data['full_name']}\n"
    text += f"📞 Телефон: {data['phone']}\n"
    request_data = {"full_name": data['full_name'], "phone": data['phone']}
    req_id = save_connection_request(message.from_user.id, "already_connected", request_data)
    try:
        await bot.send_message(GROUP_CONNECT, text, reply_markup=get_connection_buttons(req_id))
        await message.answer(
            "✅ Заявка отправлена.\n\n"
            "Менеджер рассмотрит её в ближайшее время.\n"
            "Сообщение подтверждения придет в этот чат."
        )
        set_user_status(message.from_user.id, "pending_connection")
    except Exception as e:
        logger.error(f"Ошибка отправки: {e}")
        await message.answer("❌ Ошибка отправки.")
    await state.clear()

# --- Кнопки менеджера для подключения ---
@dp.callback_query(F.data.startswith("conn_approve_"))
async def approve_connection(callback: CallbackQuery):
    req_id = int(callback.data.split("_")[2])
    update_connection_request_status(req_id, "approved")
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute("SELECT user_id FROM connection_requests WHERE id = ?", (req_id,))
    row = cur.fetchone()
    conn.close()
    if row:
        user_id = row[0]
        if user_id and user_id > 0 and user_id != bot.id:
            set_user_status(user_id, "connected")
            msg = (
                "✅ Ваша заявка одобрена! Теперь вы можете записываться на смены.\n\n"
                "📌 Напоминание: заявки на смены обрабатываются в течение 30 минут с 8:00 до 22:00 по МСК. Планируйте смену заранее!\n\n"
                "🔹 Полезные ссылки:\n"
                "📢 Наш канал с актуальной информацией: t.me/GDKtaksi\n"
                "💬 Чат водителей: t.me/GDKchatt\n\n"
                "Подписывайтесь, чтобы быть в курсе новостей и общаться с коллегами."
            )
            try:
                await bot.send_message(user_id, msg, reply_markup=get_main_keyboard("connected"))
                logger.info(f"Уведомление об одобрении отправлено пользователю {user_id}")
            except Exception as e:
                logger.error(f"Не удалось отправить сообщение пользователю {user_id}: {e}")
        else:
            logger.warning(f"Попытка одобрить заявку для бота (user_id={user_id})")
    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.answer("✅ Подключен")

@dp.callback_query(F.data.startswith("conn_reject_"))
async def reject_connection(callback: CallbackQuery):
    req_id = int(callback.data.split("_")[2])
    update_connection_request_status(req_id, "rejected")
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute("SELECT user_id FROM connection_requests WHERE id = ?", (req_id,))
    row = cur.fetchone()
    conn.close()
    if row:
        user_id = row[0]
        if user_id and user_id > 0 and user_id != bot.id:
            set_user_status(user_id, "rejected")
            try:
                await bot.send_message(user_id, "❌ Заявка отклонена. Свяжитесь с менеджером для уточнений.", reply_markup=get_main_keyboard("rejected"))
                logger.info(f"Уведомление об отказе отправлено пользователю {user_id}")
            except Exception as e:
                logger.error(f"Не удалось отправить сообщение пользователю {user_id}: {e}")
    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.answer("❌ Отказано")

# --- Запись на смену ---
@dp.callback_query(F.data == "new_shift")
async def new_shift(callback: CallbackQuery, state: FSMContext):
    user_id = callback.from_user.id
    if user_id == bot.id:
        await callback.answer("❌ Бот не может записываться на смены.")
        return
    user = get_user(user_id)
    if not user or user.get("status") != "connected":
        await callback.answer("❌ Доступ запрещён. Сначала подключитесь к парку.")
        return
    full_name = user.get("full_name")
    if not full_name:
        await callback.message.answer("⚠️ Ваше ФИО не найдено. Заполните анкету подключения.")
        return
    await state.update_data(full_name=full_name)
    if user.get("phone"):
        await state.update_data(phone=user["phone"])
        await callback.message.answer("🏙 Введите город, где будете работать:")
        await state.set_state(ShiftForm.city)
    else:
        await callback.message.answer("📞 Укажите ваш контактный номер телефона (с +7):")
        await state.set_state(ShiftForm.phone)
    await callback.answer()

@dp.message(ShiftForm.phone)
async def shift_phone(m: Message, state: FSMContext):
    await state.update_data(phone=m.text)
    await m.answer("🏙 Введите город, где будете работать:")
    await state.set_state(ShiftForm.city)

@dp.message(ShiftForm.city)
async def shift_city(m: Message, state: FSMContext):
    await state.update_data(city=m.text)
    await m.answer("📅 Введите дату смены в формате ДД.ММ.ГГГГ (например, 01.01.1984):")
    await state.set_state(ShiftForm.date)

@dp.message(ShiftForm.date)
async def shift_date(m: Message, state: FSMContext):
    try:
        datetime.strptime(m.text.strip(), "%d.%m.%Y")
    except:
        await m.answer("❌ Неверный формат. Используйте ДД.ММ.ГГГГ")
        return
    await state.update_data(date=m.text)
    await m.answer("⏰ Введите время начала смены (ЧЧ:ММ, например 09:00):")
    await state.set_state(ShiftForm.start_time)

@dp.message(ShiftForm.start_time)
async def shift_start_time(m: Message, state: FSMContext):
    t = m.text.strip()
    if len(t) != 5 or t[2] != ':':
        await m.answer("❌ Неверный формат. Используйте ЧЧ:ММ")
        return
    await state.update_data(start_time=t)
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="12 часов", callback_data="shift_duration_12"),
         InlineKeyboardButton(text="24 часа", callback_data="shift_duration_24")]
    ])
    await m.answer("🕒 Выберите длительность смены:", reply_markup=kb)
    await state.set_state(ShiftForm.duration)

@dp.callback_query(ShiftForm.duration, F.data.startswith("shift_duration_"))
async def shift_duration(callback: CallbackQuery, state: FSMContext):
    duration = "12" if callback.data == "shift_duration_12" else "24"
    await state.update_data(duration=duration)
    data = await state.get_data()
    if data.get("phone"):
        await ask_bonus(callback.message, state)
    else:
        await callback.message.answer("📞 Введите ваш номер телефона (с +7):")
        await state.set_state(ShiftForm.phone)
    await callback.answer()

async def ask_bonus(message: Message, state: FSMContext):
    await message.answer(
        "🎁 У вас есть бонус-код? Введите его или нажмите кнопку «Пропустить».",
        reply_markup=get_bonus_keyboard()
    )
    await state.set_state(ShiftForm.bonus_code)

@dp.callback_query(F.data == "skip_bonus", StateFilter(ShiftForm.bonus_code))
async def skip_bonus(callback: CallbackQuery, state: FSMContext):
    await state.update_data(bonus_code=None)
    await finish_shift_request(callback.message, state)
    await callback.answer()

@dp.message(ShiftForm.bonus_code)
async def process_bonus_code(message: Message, state: FSMContext):
    await state.update_data(bonus_code=message.text)
    await finish_shift_request(message, state)

async def finish_shift_request(message: Message, state: FSMContext):
    data = await state.get_data()
    user_id = message.from_user.id
    if user_id == bot.id:
        await message.answer("❌ Ошибка: бот не может создавать заявки.")
        return
    shift_text = (
        f"📅 ЗАЯВКА НА СМЕНУ\n\n"
        f"👤 ФИО: {data['full_name']}\n"
        f"🏙 Город: {data['city']}\n"
        f"📅 Дата: {data['date']}\n"
        f"⏰ Начало: {data['start_time']}\n"
        f"🕒 Длительность: {data['duration']} ч\n"
        f"📞 Телефон: {data.get('phone')}\n"
        f"🎁 Бонус-код: {data.get('bonus_code', 'не указан')}\n"
        f"🆔 User ID: {user_id}\n"
        f"👤 Username: @{message.from_user.username or 'нет'}"
    )
    shift_data = {k: data[k] for k in ["city","full_name","date","start_time","duration","phone"]}
    req_id = save_shift_request(user_id, shift_data, data.get('bonus_code'))
    if req_id == -1:
        await message.answer("❌ Ошибка: не удалось создать заявку.")
        return
    try:
        await bot.send_message(GROUP_SHIFT, shift_text, reply_markup=get_shift_buttons(req_id))
        await message.answer("✅ Заявка принята!\n\nМенеджер активирует смену.\nСообщение подтверждения придет в этот чат в ближайшее время.")
        logger.info(f"Заявка на смену от {user_id} отправлена в группу")
    except Exception as e:
        logger.error(f"Ошибка отправки в группу: {e}")
        await message.answer("❌ Ошибка отправки.")
    await state.clear()

# --- Активация и отказ смены ---
@dp.callback_query(F.data.startswith("shift_approve_"))
async def approve_shift(callback: CallbackQuery):
    req_id = int(callback.data.split("_")[2])
    update_shift_request_status(req_id, "approved")
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute("SELECT user_id, shift_data FROM shift_requests WHERE id = ?", (req_id,))
    row = cur.fetchone()
    conn.close()
    if row:
        user_id = row[0]
        sd = json.loads(row[1])
        if user_id and user_id > 0 and user_id != bot.id:
            asyncio.create_task(schedule_reminders(user_id, sd['date'], sd['start_time']))
            try:
                await bot.send_message(
                    user_id,
                    f"✅ Смена активирована!\n"
                    f"📅 {sd['date']} {sd['start_time']} ({sd['duration']} ч)\n\n"
                    f"🎁 Подключай друзей к парку — получай бесплатные смены и другие бонусы в подарок!\n"
                    f"Для того чтобы стать партнером, обратитесь к менеджеру.\n\n"
                    f"⏰ Напоминания придут за 1 час и за 15 минут до начала."
                )
                logger.info(f"Уведомление об активации смены отправлено пользователю {user_id}")
                user = get_user(user_id)
                if user and user.get("status") == "connected":
                    await bot.send_message(user_id, "Вы можете записаться на новую смену или воспользоваться другими услугами:", reply_markup=get_main_keyboard("connected"))
            except Exception as e:
                logger.error(f"Не удалось отправить сообщение пользователю {user_id}: {e}")
        else:
            logger.warning(f"Некорректный user_id {user_id} при активации смены (ID бота)")
    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.answer("✅ Активирована")

@dp.callback_query(F.data.startswith("shift_reject_"))
async def reject_shift(callback: CallbackQuery):
    req_id = int(callback.data.split("_")[2])
    update_shift_request_status(req_id, "rejected")
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute("SELECT user_id, shift_data FROM shift_requests WHERE id = ?", (req_id,))
    row = cur.fetchone()
    conn.close()
    if row:
        user_id = row[0]
        sd = json.loads(row[1])
        if user_id and user_id > 0 and user_id != bot.id:
            try:
                await bot.send_message(
                    user_id,
                    f"❌ Ваша заявка на смену отклонена.\n"
                    f"📅 {sd['date']} {sd['start_time']} ({sd['duration']} ч)\n\n"
                    f"По вопросам обращайтесь к менеджеру: @GDKmenager"
                )
                logger.info(f"Уведомление об отказе в смене отправлено пользователю {user_id}")
            except Exception as e:
                logger.error(f"Не удалось отправить сообщение пользователю {user_id}: {e}")
    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.answer("❌ Отказано")

# --- Команды менеджера ---
@dp.message(Command("block"))
async def block_user(message: Message):
    if message.from_user.id != MANAGER_ID:
        await message.answer("Нет прав.")
        return
    args = message.text.split(maxsplit=1)
    if len(args) < 2:
        await message.answer("Использование: /block +79991234567")
        return
    phone = args[1].strip()
    user = get_user_by_phone(phone)
    if not user:
        await message.answer(f"Пользователь с номером {phone} не найден.")
        return
    set_user_blocked(user["user_id"], 1)
    await message.answer(f"Пользователь {user['full_name']} (ID: {user['user_id']}) заблокирован.")
    try:
        await bot.send_message(user["user_id"], "🚫 Ваш доступ был заблокирован. Обратитесь к менеджеру.")
    except:
        pass

@dp.message(Command("unblock"))
async def unblock_user(message: Message):
    if message.from_user.id != MANAGER_ID:
        await message.answer("Нет прав.")
        return
    args = message.text.split(maxsplit=1)
    if len(args) < 2:
        await message.answer("Использование: /unblock +79991234567")
        return
    phone = args[1].strip()
    user = get_user_by_phone(phone)
    if not user:
        await message.answer(f"Пользователь с номером {phone} не найден.")
        return
    set_user_blocked(user["user_id"], 0)
    await message.answer(f"Пользователь {user['full_name']} (ID: {user['user_id']}) разблокирован.")
    try:
        await bot.send_message(user["user_id"], "✅ Ваш доступ восстановлен.")
    except:
        pass

@dp.message(Command("broadcast"))
async def broadcast(message: Message):
    if message.from_user.id != MANAGER_ID:
        await message.answer("Нет прав.")
        return
    text = message.text.replace("/broadcast", "", 1).strip()
    if not text:
        await message.answer("Использование: /broadcast текст сообщения")
        return
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute("SELECT user_id FROM users WHERE blocked = 0")
    users = cur.fetchall()
    conn.close()
    sent = 0
    for (user_id,) in users:
        if user_id == bot.id:
            continue
        try:
            await bot.send_message(user_id, text)
            sent += 1
            await asyncio.sleep(0.05)
        except:
            pass
    await message.answer(f"✅ Рассылка отправлена {sent} пользователям.")

@dp.message(Command("stats"))
async def cmd_stats(message: Message):
    if message.from_user.id != MANAGER_ID:
        await message.answer("Нет прав.")
        return
    stats = get_daily_stats()
    await message.answer(
        f"📊 Статистика за {stats['date']}:\n\n"
        f"🆕 Новых заявок: {stats['new_requests']}\n"
        f"✅ Одобрено: {stats['approved_requests']}\n"
        f"❌ Отклонено: {stats['rejected_requests']}\n"
        f"🚖 Активировано смен: {stats['shifts_activated']}\n"
        f"🚫 Отказано в сменах: {stats['shifts_rejected']}"
    )

@dp.message(Command("reset"))
async def reset_user(message: Message):
    if message.from_user.id != MANAGER_ID:
        await message.answer("Только для менеджера.")
        return
    args = message.text.split(maxsplit=1)
    if len(args) < 2:
        await message.answer("Использование: /reset user_id")
        return
    try:
        user_id = int(args[1])
    except:
        await message.answer("Нужен числовой user_id.")
        return
    set_user_status(user_id, "new")
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute("DELETE FROM connection_requests WHERE user_id = ?", (user_id,))
    cur.execute("DELETE FROM shift_requests WHERE user_id = ?", (user_id,))
    conn.commit()
    conn.close()
    await message.answer(f"Пользователь {user_id} сброшен.")

@dp.message(Command("cancel"))
async def cancel_cmd(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("❌ Действие отменено. Напишите /start")

@dp.message(Command("help"))
async def help_cmd(message: Message):
    await message.answer(
        "Справка\n\n"
        "/start – главное меню\n"
        "/cancel – отменить текущее действие\n"
        "/help – справка\n\n"
        "Для подключения к парку нажмите «Подключиться к парку» и следуйте инструкциям.\n"
        "После одобрения появится запись на смены."
    )

# --- Планировщик ежедневной статистики ---
async def scheduler():
    while True:
        now = datetime.now()
        if now.hour == 23 and now.minute == 59:
            stats = get_daily_stats()
            await bot.send_message(
                MANAGER_ID,
                f"📊 Ежедневный отчёт за {stats['date']}:\n\n"
                f"🆕 Новых заявок: {stats['new_requests']}\n"
                f"✅ Одобрено: {stats['approved_requests']}\n"
                f"❌ Отклонено: {stats['rejected_requests']}\n"
                f"🚖 Активировано смен: {stats['shifts_activated']}\n"
                f"🚫 Отказано в сменах: {stats['shifts_rejected']}"
            )
            record_daily_stats()
            await asyncio.sleep(60)
        await asyncio.sleep(30)

async def main():
    logger.info("Бот запущен (финальная версия с усиленной защитой)")
    asyncio.create_task(scheduler())
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())