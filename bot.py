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
        label = d.strftime("%a %d.%m") + (" · сегодня" if i == 0 else "")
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
        label = d.strftime("%a %d.%m") + (" · выходной" if DB.is_day_off(d.isoformat()) else (f" · {len(free)} слотов" if free else " · нет мест"))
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
    await call.answer("Запись отменена." if ok else "Не удалось отменить запись.", show_alert=True)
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
    await call.answer("Статус изменён.")
    await adm_services(call)

@dp.callback_query(F.data == "adm_bookings")
async def adm_bookings(call: CallbackQuery):
    if not is_admin(call.from_user.id): return await call.answer("Нет доступа.", show_alert=True)
    rows = DB.all_bookings()
    if not rows:
        text = "Записей пока нет."
    else:
        text = "📖 <b>Последние записи</b>\n\n" + "\n\n".join(
            f"#{r['id']} · {r['client_name']} ({r['phone']})\n{r['service_title']}\n{r['day']} в {r['time']} · {'Подтверждена' if r['status'] == 'active' else 'Отменена'}"
            for r in rows[:30]
        )
    await call.message.edit_text(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Назад", callback_data="admin_back")]
    ]))
    await call.answer()

@dp.callback_query(F.data == "adm_hours")
async def adm_hours(call: CallbackQuery):
    if not is_admin(call.from_user.id): return await call.answer("Нет доступа.", show_alert=True)
    await call.message.edit_text(
        f"⏰ <b>Текущее расписание</b>\nРабочее время: {OPEN_HOUR:02d}:00–{CLOSE_HOUR:02d}:00\n"
        f"Шаг записи: {SLOT_MINUTES} минут\nЧасовой пояс: {TIMEZONE}\n\n"
        "Чтобы изменить расписание, отредактируйте OPEN_HOUR, CLOSE_HOUR, SLOT_MINUTES и TIMEZONE в файле .env, затем перезапустите бота.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="Назад", callback_data="admin_back")]
        ])
    )
    await call.answer()

@dp.callback_query(F.data == "admin_back")
async def admin_back(call: CallbackQuery):
    if not is_admin(call.from_user.id): return await call.answer("Нет доступа.", show_alert=True)
    await call.message.edit_text("✨ <b>Панель управления MEDDIS</b>", reply_markup=admin_kb())
    await call.answer()

async def main():
    if not TOKEN:
        raise RuntimeError("Укажите BOT_TOKEN в .env. Получить токен официально можно через @BotFather.")
    DB.init()
    bot = Bot(TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
