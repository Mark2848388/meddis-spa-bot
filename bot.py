import asyncio
import logging
import os
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
)
from dotenv import load_dotenv

from database import DB

load_dotenv()
TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_IDS = {int(x.strip()) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip().isdigit()}
TIMEZONE = os.getenv("TIMEZONE", "Europe/Berlin")
CURRENCY = os.getenv("CURRENCY", "€")
OPEN_HOUR = int(os.getenv("OPEN_HOUR", "10"))
CLOSE_HOUR = int(os.getenv("CLOSE_HOUR", "20"))
SLOT_MINUTES = int(os.getenv("SLOT_MINUTES", "30"))
DB = DB(os.getenv("DATABASE_PATH", "meddis.sqlite3"))

logging.basicConfig(level=logging.INFO)
dp = Dispatcher()

class BookingFlow(StatesGroup):
    service = State()
    day = State()
    time = State()
    name = State()
    phone = State()

class AddServiceFlow(StatesGroup):
    title = State()
    price = State()
    duration = State()

class ScheduleFlow(StatesGroup):
    opening = State()
    closing = State()
    step = State()

class CertificateFlow(StatesGroup):
    amount = State()
    recipient = State()

def is_admin(user_id: int) -> bool:
    return user_id in ADMIN_IDS

def main_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✦ Записаться на массаж", callback_data="book")],
        [InlineKeyboardButton(text="Услуги и цены", callback_data="services"),
         InlineKeyboardButton(text="Мои записи", callback_data="mybookings")],
        [InlineKeyboardButton(text="Подарочный сертификат", callback_data="gift_info")],
        [InlineKeyboardButton(text="Контакты MEDDIS", callback_data="contacts")],
    ])

def admin_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Календарь / выходные", callback_data="adm_calendar")],
        [InlineKeyboardButton(text="Рабочие часы", callback_data="adm_hours"),
         InlineKeyboardButton(text="Статистика", callback_data="adm_stats")],
        [InlineKeyboardButton(text="Записи и посещения", callback_data="adm_bookings")],
        [InlineKeyboardButton(text="➕ Добавить услугу", callback_data="adm_add")],
        [InlineKeyboardButton(text="🎁 Выпустить сертификат", callback_data="adm_cert")],
        [InlineKeyboardButton(text="Сертификаты", callback_data="adm_certs")],
        [InlineKeyboardButton(text="Услуги", callback_data="adm_services")],
    ])

def money(value):
    return f"{value:.2f} {CURRENCY}"

def local_now():
    return datetime.now(ZoneInfo(TIMEZONE))

def parse_day(s):
    return date.fromisoformat(s)

@dp.message(CommandStart())
async def start(message: Message):
    DB.ensure_user(message.from_user.id, message.from_user.full_name, message.from_user.username or "")
    await message.answer(
        "✦ <b>MEDDIS</b>\n<i>Искусство заботы о теле</i>\n\n"
        "Персональный массаж. Внимание к каждой детали.\n"
        "Выберите услугу и удобное время — свободные слоты подтверждаются автоматически.\n\n"
        "──────────────\n<b>Ваше время для восстановления.</b>",
        reply_markup=main_kb()
    )

@dp.message(Command("myid"))
async def myid(message: Message):
    await message.answer(f"Ваш Telegram ID: <code>{message.from_user.id}</code>")

@dp.message(Command("admin"))
async def admin(message: Message):
    if not is_admin(message.from_user.id):
        return await message.answer("Доступ закрыт.")
    await message.answer("✨ <b>Панель управления MEDDIS</b>", reply_markup=admin_kb())

@dp.callback_query(F.data == "home")
async def home(call: CallbackQuery, state: FSMContext):
    await state.clear()
    await call.message.edit_text("✦ <b>MEDDIS</b>\n<i>Искусство заботы о теле</i>\n\n<b>Ваше время для восстановления.</b>", reply_markup=main_kb())
    await call.answer()

@dp.callback_query(F.data == "services")
async def services(call: CallbackQuery):
    rows = DB.services(active_only=True)
    if not rows:
        text = "Каталог пока заполняется. Скоро здесь появятся услуги MEDDIS."
    else:
        text = "✨ <b>Услуги MEDDIS</b>\n\n" + "\n\n".join(
            f"<b>{r['title']}</b>\n{r['duration']} мин · {money(r['price'])}"
            for r in rows
        )
    await call.message.edit_text(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Записаться", callback_data="book")],
        [InlineKeyboardButton(text="Назад", callback_data="home")]
    ]))
    await call.answer()

@dp.callback_query(F.data == "contacts")
async def contacts(call: CallbackQuery):
    address = os.getenv("SALON_ADDRESS", "Адрес будет добавлен позже")
    phone = os.getenv("SALON_PHONE", "Телефон будет добавлен позже")
    await call.message.edit_text(
        f"📍 <b>MEDDIS SPA</b>\n{address}\n\n☎️ {phone}",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="Назад", callback_data="home")]
        ])
    )
    await call.answer()

@dp.callback_query(F.data == "book")
async def book_start(call: CallbackQuery, state: FSMContext):
    rows = DB.services(active_only=True)
    if not rows:
        await call.answer("Каталог услуг пока не настроен.", show_alert=True)
        return
    buttons = [[InlineKeyboardButton(
        text=f"{r['title']} · {r['duration']} мин · {money(r['price'])}",
        callback_data=f"svc:{r['id']}"
    )] for r in rows]
    buttons.append([InlineKeyboardButton(text="Отмена", callback_data="home")])
    await state.set_state(BookingFlow.service)
    await call.message.edit_text("Выберите услугу:", reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))
    await call.answer()

@dp.callback_query(BookingFlow.service, F.data.startswith("svc:"))
async def choose_service(call: CallbackQuery, state: FSMContext):
    sid = int(call.data.split(":")[1])
    service = DB.service(sid)
    if not service or not service["active"]:
        await call.answer("Эта услуга больше недоступна.", show_alert=True)
        return
    await state.update_data(service_id=sid)
    buttons = []
    for i in range(21):
        d = local_now().date() + timedelta(days=i)
        key = d.isoformat()
        off = DB.is_day_off(key)
        schedule = DB.schedule((OPEN_HOUR, CLOSE_HOUR, SLOT_MINUTES))
        free = DB.available_slots(key, service["duration"], schedule["open"], schedule["close"], schedule["step"], TIMEZONE)
        label = (["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"][d.weekday()] + d.strftime(" %d.%m")) + (" · сегодня" if i == 0 else "")
        if off:
            label += " · выходной"
        elif not free:
            label += " · нет мест"
        else:
            label += f" · {len(free)} слотов"
        buttons.append([InlineKeyboardButton(
            text=label,
            callback_data=f"day:{key}" if free else "calendar_unavailable"
        )])
    buttons.append([InlineKeyboardButton(text="Отмена", callback_data="home")])
    await state.set_state(BookingFlow.day)
    await call.message.edit_text("Выберите дату:", reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))
    await call.answer()

@dp.callback_query(BookingFlow.day, F.data.startswith("day:"))
async def choose_day(call: CallbackQuery, state: FSMContext):
    d = parse_day(call.data.split(":", 1)[1])
    if d < local_now().date():
        return await call.answer("Выберите будущую дату.", show_alert=True)
    data = await state.get_data()
    service = DB.service(data["service_id"])
    schedule = DB.schedule((OPEN_HOUR, CLOSE_HOUR, SLOT_MINUTES))
    slots = DB.available_slots(d.isoformat(), service["duration"], schedule["open"], schedule["close"], schedule["step"], TIMEZONE)
    if not slots:
        return await call.answer("На эту дату свободного времени нет. Выберите другой день.", show_alert=True)
    buttons = [[InlineKeyboardButton(text=t, callback_data=f"time:{t}")] for t in slots]
    buttons.append([InlineKeyboardButton(text="Назад к датам", callback_data="back_days")])
    await state.update_data(day=d.isoformat())
    await state.set_state(BookingFlow.time)
    await call.message.edit_text(f"✦ <b>MEDDIS · {d.strftime('%d.%m.%Y')}</b>\n\nВыберите удобное время:", reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))
    await call.answer()

@dp.callback_query(F.data == "calendar_unavailable")
async def calendar_unavailable(call: CallbackQuery):
    await call.answer("На эту дату нет свободного времени.", show_alert=True)

@dp.callback_query(F.data == "back_days")
async def back_days(call: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    service = DB.service(data["service_id"])
    schedule = DB.schedule((OPEN_HOUR, CLOSE_HOUR, SLOT_MINUTES))
    buttons = []
    for i in range(21):
        d = local_now().date() + timedelta(days=i)
        free = DB.available_slots(d.isoformat(), service["duration"], schedule["open"], schedule["close"], schedule["step"], TIMEZONE)
        label = (["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"][d.weekday()] + d.strftime(" %d.%m")) + (" · выходной" if DB.is_day_off(d.isoformat()) else (f" · {len(free)} слотов" if free else " · нет мест"))
        buttons.append([InlineKeyboardButton(text=label, callback_data=f"day:{d.isoformat()}" if free else "calendar_unavailable")])
    await state.set_state(BookingFlow.day)
    await call.message.edit_text("Выберите дату:", reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))
    await call.answer()

@dp.callback_query(BookingFlow.time, F.data.startswith("time:"))
async def choose_time(call: CallbackQuery, state: FSMContext):
    await state.update_data(time=call.data.split(":", 1)[1])
    await state.set_state(BookingFlow.name)
    await call.message.edit_text("Как к вам обращаться? Напишите имя:")
    await call.answer()

@dp.message(BookingFlow.name)
async def enter_name(message: Message, state: FSMContext):
    name = message.text.strip() if message.text else ""
    if len(name) < 2 or len(name) > 60:
        return await message.answer("Пожалуйста, укажите имя (от 2 до 60 символов).")
    await state.update_data(client_name=name)
    await state.set_state(BookingFlow.phone)
    await message.answer("Оставьте номер телефона для подтверждения записи:")

@dp.message(BookingFlow.phone)
async def enter_phone(message: Message, state: FSMContext, bot: Bot):
    phone = message.text.strip() if message.text else ""
    if len(phone) < 5 or len(phone) > 30:
        return await message.answer("Проверьте номер телефона и отправьте его ещё раз.")
    data = await state.get_data()
    service = DB.service(data["service_id"])
    if not service:
        await state.clear()
        return await message.answer("Услуга не найдена. Начните запись заново.", reply_markup=main_kb())
    booking_id = DB.create_booking(
        message.from_user.id, service["id"], data["day"], data["time"],
        data["client_name"], phone, service["duration"],
        (schedule := DB.schedule((OPEN_HOUR, CLOSE_HOUR, SLOT_MINUTES)))["open"],
        schedule["close"], TIMEZONE
    )
    if not booking_id:
        await state.clear()
        return await message.answer("К сожалению, это время уже заняли. Начните запись заново.", reply_markup=main_kb())
    await state.clear()
    d = parse_day(data["day"]).strftime("%d.%m.%Y")
    await message.answer(
        "✅ <b>Запись подтверждена!</b>\n\n"
        f"Услуга: {service['title']}\nДата: {d}\nВремя: {data['time']}\n"
        f"Продолжительность: {service['duration']} мин\n"
        f"Стоимость: {money(service['price'])}\n\n"
        "Мы уже ждём вас в MEDDIS. Если планы изменятся, запись можно отменить в разделе «Мои записи».",
        reply_markup=main_kb()
    )
    if ADMIN_IDS:
        for admin_id in ADMIN_IDS:
            try:
                await bot.send_message(
                    admin_id,
                    f"✅ <b>Новая подтверждённая запись MEDDIS #{booking_id}</b>\n"
                    f"Клиент: {data['client_name']}\nТелефон: {phone}\n"
                    f"Услуга: {service['title']}\nДата: {d}, {data['time']}\n"
                    f"Telegram: <code>{message.from_user.id}</code>"
                )
            except Exception:
                logging.exception("Could not notify admin")

@dp.callback_query(F.data == "mybookings")
async def my_bookings(call: CallbackQuery):
    rows = DB.user_bookings(call.from_user.id)
    if not rows:
        text = "У вас пока нет записей."
        buttons = [[InlineKeyboardButton(text="Записаться", callback_data="book")]]
    else:
        text = "📅 <b>Ваши записи</b>\n\n"
        buttons = []
        for r in rows:
            status_label = "Подтверждена" if r["status"] == "active" else "Отменена"
            text += f"#{r['id']} · {r['service_title']}\n{r['day']} в {r['time']} · {status_label}\n\n"
            if r["status"] == "active":
                buttons.append([InlineKeyboardButton(text=f"Отменить запись #{r['id']}", callback_data=f"cancel:{r['id']}")])
    buttons.append([InlineKeyboardButton(text="Назад", callback_data="home")])
    await call.message.edit_text(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))
    await call.answer()

@dp.callback_query(F.data.startswith("cancel:"))
async def cancel_booking(call: CallbackQuery, bot: Bot):
    bid = int(call.data.split(":")[1])
    ok = DB.cancel_booking(bid, call.from_user.id)
    if not ok:
        return await call.answer("Не удалось отменить запись.", show_alert=True)
    if ok:
        for admin_id in ADMIN_IDS:
            try: await bot.send_message(admin_id, f"Отмена записи MEDDIS #{bid}.")
            except Exception: pass
    await my_bookings(call)

@dp.callback_query(F.data == "adm_add")
async def adm_add(call: CallbackQuery, state: FSMContext):
    if not is_admin(call.from_user.id): return await call.answer("Нет доступа.", show_alert=True)
    await state.set_state(AddServiceFlow.title)
    await call.message.answer("Введите название новой услуги:")
    await call.answer()

@dp.message(AddServiceFlow.title)
async def add_title(message: Message, state: FSMContext):
    await state.update_data(title=message.text.strip()[:100])
    await state.set_state(AddServiceFlow.price)
    await message.answer("Введите цену числом, например 65 или 65.50:")

@dp.message(AddServiceFlow.price)
async def add_price(message: Message, state: FSMContext):
    try:
        price = float(message.text.replace(",", "."))
        if price < 0 or price > 100000: raise ValueError()
    except Exception:
        return await message.answer("Введите корректную цену числом.")
    await state.update_data(price=price)
    await state.set_state(AddServiceFlow.duration)
    await message.answer("Введите продолжительность в минутах (например, 60):")

@dp.message(AddServiceFlow.duration)
async def add_duration(message: Message, state: FSMContext):
    try:
        duration = int(message.text)
        if duration < 15 or duration > 360: raise ValueError()
    except Exception:
        return await message.answer("Продолжительность должна быть от 15 до 360 минут.")
    data = await state.get_data()
    DB.add_service(data["title"], data["price"], duration)
    await state.clear()
    await message.answer("✅ Услуга добавлена.", reply_markup=admin_kb())

@dp.callback_query(F.data == "adm_services")
async def adm_services(call: CallbackQuery):
    if not is_admin(call.from_user.id): return await call.answer("Нет доступа.", show_alert=True)
    rows = DB.services(active_only=False)
    if not rows:
        text = "Услуг пока нет. Нажмите «Добавить услугу»."
    else:
        text = "📋 <b>Каталог услуг</b>\n\n" + "\n".join(
            f"#{r['id']} {r['title']} — {money(r['price'])}, {r['duration']} мин. " +
            ("🟢" if r["active"] else "⚪") for r in rows
        )
    await call.message.edit_text(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"Вкл/выкл #{r['id']}", callback_data=f"toggle:{r['id']}")] for r in rows
    ] + [[InlineKeyboardButton(text="Назад", callback_data="admin_back")]]))
    await call.answer()

@dp.callback_query(F.data.startswith("toggle:"))
async def toggle_service(call: CallbackQuery):
    if not is_admin(call.from_user.id): return await call.answer("Нет доступа.", show_alert=True)
    DB.toggle_service(int(call.data.split(":")[1]))
    await adm_services(call)

@dp.callback_query(F.data == "adm_bookings")
async def adm_bookings(call: CallbackQuery):
    if not is_admin(call.from_user.id): return await call.answer("Нет доступа.", show_alert=True)
    rows = DB.all_bookings()
    if not rows:
        text = "Записей пока нет."
        buttons = []
    else:
        text = "📖 <b>Последние записи</b>\n\n"
        buttons = []
        for r in rows[:30]:
            status = {"active": "Подтверждена", "cancelled": "Отменена", "completed": "Завершена"} .get(r["status"], r["status"])
            text += f"#{r['id']} · {r['client_name']} ({r['phone']})\n{r['service_title']}\n{r['day']} в {r['time']} · {status}\n\n"
            if r["status"] == "active":
                buttons.append([InlineKeyboardButton(text=f"Завершить #{r['id']}", callback_data=f"adm_done:{r['id']}")])
            elif r["status"] == "completed" and not r["paid"]:
                buttons.append([InlineKeyboardButton(text=f"Отметить оплату #{r['id']}", callback_data=f"adm_paid:{r['id']}")])
    buttons.append([InlineKeyboardButton(text="Статистика", callback_data="adm_stats")])
    buttons.append([InlineKeyboardButton(text="Назад", callback_data="admin_back")])
    await call.message.edit_text(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))
    await call.answer()

@dp.callback_query(F.data == "admin_back")
async def admin_back(call: CallbackQuery):
    if not is_admin(call.from_user.id): return await call.answer("Нет доступа.", show_alert=True)
    await call.message.edit_text("✨ <b>Панель управления MEDDIS</b>", reply_markup=admin_kb())
    await call.answer()


@dp.callback_query(F.data == "gift_info")
async def gift_info(call: CallbackQuery):
    await call.message.edit_text(
        "🎁 <b>Подарочный сертификат MEDDIS</b>\n\n"
        "Подарите время для отдыха и восстановления. Электронные сертификаты выпускаются администратором, "
        "имеют уникальный код и номинал. Чтобы оформить сертификат, свяжитесь с нами.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="Контакты", callback_data="contacts")],
            [InlineKeyboardButton(text="В главное меню", callback_data="home")]
        ])
    )
    await call.answer()

@dp.callback_query(F.data == "adm_calendar")
async def adm_calendar(call: CallbackQuery):
    if not is_admin(call.from_user.id):
        return await call.answer("Нет доступа.", show_alert=True)
    buttons = []
    schedule = DB.schedule((OPEN_HOUR, CLOSE_HOUR, SLOT_MINUTES))
    for i in range(28):
        d = local_now().date() + timedelta(days=i)
        key = d.isoformat()
        off = DB.is_day_off(key)
        with DB.connect() as c:
            count = c.execute("SELECT COUNT(*) n FROM bookings WHERE day=? AND status='active'", (key,)).fetchone()["n"]
        label = (["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"][d.weekday()] + d.strftime(" %d.%m")) + (" · ВЫХОДНОЙ" if off else f" · записей: {count}")
        buttons.append([InlineKeyboardButton(text=label, callback_data=f"admday:{key}")])
    buttons.append([InlineKeyboardButton(text="Назад", callback_data="admin_back")])
    await call.message.edit_text(
        "📆 <b>Календарь MEDDIS</b>\nНажмите на дату, чтобы открыть или закрыть её для записи. "
        "Даты с существующими записями нельзя закрыть, пока записи не перенесены или не отменены.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons)
    )
    await call.answer()

@dp.callback_query(F.data.startswith("admday:"))
async def adm_toggle_day(call: CallbackQuery):
    if not is_admin(call.from_user.id):
        return await call.answer("Нет доступа.", show_alert=True)
    day = call.data.split(":", 1)[1]
    try:
        selected = parse_day(day)
        if selected < local_now().date():
            return await call.answer("Нельзя менять прошедшие даты.", show_alert=True)
    except ValueError:
        return await call.answer("Некорректная дата.", show_alert=True)
    if not DB.is_day_off(day):
        with DB.connect() as c:
            count = c.execute("SELECT COUNT(*) n FROM bookings WHERE day=? AND status='active'", (day,)).fetchone()["n"]
        if count:
            return await call.answer("На этот день уже есть записи. Сначала отмените или перенесите их.", show_alert=True)
    DB.toggle_day_off(day)
    await adm_calendar(call)

@dp.callback_query(F.data == "adm_hours")
async def adm_hours(call: CallbackQuery):
    if not is_admin(call.from_user.id):
        return await call.answer("Нет доступа.", show_alert=True)
    schedule = DB.schedule((OPEN_HOUR, CLOSE_HOUR, SLOT_MINUTES))
    await call.message.edit_text(
        f"⏰ <b>Расписание MEDDIS</b>\nРабочее время: {schedule['open']:02d}:00–{schedule['close']:02d}:00\n"
        f"Шаг между слотами: {schedule['step']} минут\nЧасовой пояс: {TIMEZONE}\n\n"
        "Изменения сохраняются в базе и применяются сразу, без перезапуска.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="Изменить начало", callback_data="schedule_open")],
            [InlineKeyboardButton(text="Изменить окончание", callback_data="schedule_close")],
            [InlineKeyboardButton(text="Изменить шаг", callback_data="schedule_step")],
            [InlineKeyboardButton(text="Назад", callback_data="admin_back")]
        ])
    )
    await call.answer()

@dp.callback_query(F.data.in_({"schedule_open", "schedule_close", "schedule_step"}))
async def schedule_prompt(call: CallbackQuery, state: FSMContext):
    if not is_admin(call.from_user.id):
        return await call.answer("Нет доступа.", show_alert=True)
    target = {"schedule_open": ScheduleFlow.opening, "schedule_close": ScheduleFlow.closing, "schedule_step": ScheduleFlow.step}[call.data]
    await state.set_state(target)
    prompts = {
        "schedule_open": "Введите час начала работы от 0 до 22 (например, 9):",
        "schedule_close": "Введите час окончания работы от 1 до 23 (например, 20):",
        "schedule_step": "Введите шаг записи в минутах: 15, 30 или 60:"
    }
    await call.message.answer(prompts[call.data])
    await call.answer()

@dp.message(ScheduleFlow.opening)
async def schedule_set_open(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        await state.clear()
        return
    try:
        value = int(message.text)
        current = DB.schedule((OPEN_HOUR, CLOSE_HOUR, SLOT_MINUTES))
        if not 0 <= value <= 22 or value >= current["close"]:
            raise ValueError()
    except (ValueError, TypeError):
        return await message.answer("Некорректное значение. Начало должно быть от 0 до 22 и раньше окончания.")
    DB.set_setting("open_hour", value)
    await state.clear()
    await message.answer(f"✅ Начало рабочего дня: {value:02d}:00", reply_markup=admin_kb())

@dp.message(ScheduleFlow.closing)
async def schedule_set_close(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        await state.clear()
        return
    try:
        value = int(message.text)
        current = DB.schedule((OPEN_HOUR, CLOSE_HOUR, SLOT_MINUTES))
        if not 1 <= value <= 23 or value <= current["open"]:
            raise ValueError()
    except (ValueError, TypeError):
        return await message.answer("Окончание должно быть от 1 до 23 и позже начала.")
    DB.set_setting("close_hour", value)
    await state.clear()
    await message.answer(f"✅ Окончание рабочего дня: {value:02d}:00", reply_markup=admin_kb())

@dp.message(ScheduleFlow.step)
async def schedule_set_step(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        await state.clear()
        return
    try:
        value = int(message.text)
        if value not in (15, 30, 60):
            raise ValueError()
    except (ValueError, TypeError):
        return await message.answer("Доступные значения: 15, 30 или 60 минут.")
    DB.set_setting("slot_minutes", value)
    await state.clear()
    await message.answer(f"✅ Шаг записи: {value} минут", reply_markup=admin_kb())

@dp.callback_query(F.data == "adm_stats")
async def adm_stats(call: CallbackQuery):
    if not is_admin(call.from_user.id):
        return await call.answer("Нет доступа.", show_alert=True)
    data = DB.stats()
    await call.message.edit_text(
        "📊 <b>Статистика MEDDIS</b>\n\n"
        f"Клиенты: <b>{data['clients']}</b>\n"
        f"Завершённые посещения: <b>{data['visits']}</b>\n"
        f"Активные записи: <b>{data['active']}</b>\n"
        f"Оплаченная выручка: <b>{money(data['revenue'])}</b>\n\n"
        "<i>Выручка учитывает только посещения, которые администратор отметил как завершённые и оплаченные.</i>",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="Обновить", callback_data="adm_stats")],
            [InlineKeyboardButton(text="Назад", callback_data="admin_back")]
        ])
    )
    await call.answer()

@dp.callback_query(F.data.startswith("adm_done:"))
async def adm_done(call: CallbackQuery):
    if not is_admin(call.from_user.id):
        return await call.answer("Нет доступа.", show_alert=True)
    bid = int(call.data.split(":")[1])
    ok = DB.mark_completed(bid)
    await call.answer("Посещение завершено." if ok else "Не удалось изменить запись.", show_alert=True)
    await call.message.answer("Теперь можно отметить оплату:", reply_markup=InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"Оплачено · запись #{bid}", callback_data=f"adm_paid:{bid}")],
        [InlineKeyboardButton(text="К записям", callback_data="adm_bookings")]
    ]))

@dp.callback_query(F.data.startswith("adm_paid:"))
async def adm_paid(call: CallbackQuery):
    if not is_admin(call.from_user.id):
        return await call.answer("Нет доступа.", show_alert=True)
    bid = int(call.data.split(":")[1])
    ok = DB.mark_paid(bid)
    if not ok:
        return await call.answer("Сначала отметьте посещение завершённым.", show_alert=True)
    await call.answer("Оплата учтена в выручке.", show_alert=True)
    data = DB.stats()
    await call.message.edit_text(
        "📊 <b>Статистика MEDDIS</b>\\n\\n"
        f"Клиенты: <b>{data['clients']}</b>\\n"
        f"Завершённые посещения: <b>{data['visits']}</b>\\n"
        f"Активные записи: <b>{data['active']}</b>\\n"
        f"Оплаченная выручка: <b>{money(data['revenue'])}</b>",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="Записи", callback_data="adm_bookings")],
            [InlineKeyboardButton(text="Назад", callback_data="admin_back")]
        ])
    )

@dp.callback_query(F.data == "adm_cert")
async def adm_cert(call: CallbackQuery, state: FSMContext):
    if not is_admin(call.from_user.id):
        return await call.answer("Нет доступа.", show_alert=True)
    await state.set_state(CertificateFlow.amount)
    await call.message.answer("Введите номинал сертификата числом, например 50 или 100:")
    await call.answer()

@dp.message(CertificateFlow.amount)
async def cert_amount(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        await state.clear()
        return
    try:
        amount = float(message.text.replace(",", "."))
        if not 5 <= amount <= 5000:
            raise ValueError()
    except (ValueError, TypeError, AttributeError):
        return await message.answer("Укажите сумму от 5 до 5000.")
    await state.update_data(cert_amount=amount)
    await state.set_state(CertificateFlow.recipient)
    await message.answer("Кому предназначен сертификат? Укажите имя получателя:")

@dp.message(CertificateFlow.recipient)
async def cert_recipient(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        await state.clear()
        return
    recipient = (message.text or "").strip()
    if not 2 <= len(recipient) <= 80:
        return await message.answer("Имя получателя должно содержать от 2 до 80 символов.")
    data = await state.get_data()
    cert = DB.create_certificate(data["cert_amount"], recipient)
    await state.clear()
    await message.answer(
        "✦ <b>ЭЛЕКТРОННЫЙ СЕРТИФИКАТ MEDDIS</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"Для: <b>{recipient}</b>\n"
        f"Номинал: <b>{money(cert['amount'])}</b>\n"
        f"Код: <code>{cert['code']}</code>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "Предъявите этот код администратору при оплате услуги. Сертификат одноразовый.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="Скопировать код", callback_data=f"cert_copy_hint:{cert['id']}")],
            [InlineKeyboardButton(text="В админ-панель", callback_data="admin_back")]
        ])
    )

@dp.callback_query(F.data.startswith("cert_copy_hint:"))
async def cert_copy_hint(call: CallbackQuery):
    await call.answer("Нажмите и удерживайте код в сообщении выше, чтобы скопировать.", show_alert=True)

@dp.callback_query(F.data == "adm_certs")
async def adm_certs(call: CallbackQuery):
    if not is_admin(call.from_user.id):
        return await call.answer("Нет доступа.", show_alert=True)
    rows = DB.certificates()
    if not rows:
        text = "Сертификаты ещё не выпускались."
    else:
        text = "🎁 <b>Сертификаты MEDDIS</b>\n\n" + "\n\n".join(
            f"<b>{r['code']}</b> · {money(r['amount'])}\nДля: {r['recipient']} · {'Использован' if r['redeemed'] else 'Активен'}"
            for r in rows
        )
    buttons = [[InlineKeyboardButton(text=f"Погасить {r['code']}", callback_data=f"cert_redeem:{r['code']}")]
               for r in rows if not r["redeemed"]]
    buttons.append([InlineKeyboardButton(text="Назад", callback_data="admin_back")])
    await call.message.edit_text(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))
    await call.answer()

@dp.callback_query(F.data.startswith("cert_redeem:"))
async def cert_redeem(call: CallbackQuery):
    if not is_admin(call.from_user.id):
        return await call.answer("Нет доступа.", show_alert=True)
    code = call.data.split(":", 1)[1]
    ok = DB.redeem_certificate(code)
    if not ok:
        return await call.answer("Код уже использован или не найден.", show_alert=True)
    await call.answer("Сертификат отмечен использованным.", show_alert=True)
    await call.message.edit_text("Сертификат погашен.", reply_markup=InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="К сертификатам", callback_data="adm_certs")],
        [InlineKeyboardButton(text="Назад", callback_data="admin_back")]
    ]))

async def reminder_loop(bot: Bot):
    while True:
        try:
            now = local_now()
            for row, minutes_left in DB.upcoming_for_reminders(now, 1450):
                reminder_type = None
                if 1430 <= minutes_left <= 1445:
                    reminder_type = "24h"
                elif 110 <= minutes_left <= 125:
                    reminder_type = "2h"
                if not reminder_type or DB.reminder_was_sent(row["id"], reminder_type):
                    continue
                try:
                    await bot.send_message(
                        row["user_id"],
                        "✦ <b>Напоминание MEDDIS</b>\n\n"
                        f"Завтра/скоро у вас массаж: <b>{row['service_title']}</b>\n"
                        f"Дата: {row['day']} в {row['time']}\n"
                        f"Адрес: {os.getenv('SALON_ADDRESS', 'уточните у администратора')}\n\n"
                        "Будем рады видеть вас!"
                    )
                    DB.mark_reminder_sent(row["id"], reminder_type)
                except Exception:
                    logging.exception("Could not send booking reminder")
        except Exception:
            logging.exception("Reminder scheduler failed")
        await asyncio.sleep(300)

async def main():
    if not TOKEN:
        raise RuntimeError("Укажите BOT_TOKEN в .env. Получить токен официально можно через @BotFather.")
    DB.init()
    bot = Bot(TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    reminder_task = asyncio.create_task(reminder_loop(bot))
    try:
        await dp.start_polling(bot)
    finally:
        reminder_task.cancel()
        await bot.session.close()

if __name__ == "__main__":
    asyncio.run(main())
