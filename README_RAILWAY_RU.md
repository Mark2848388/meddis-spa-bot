# Развёртывание MEDDIS на Railway через GitHub (с телефона)

1. Создай **пустой private repository** на GitHub, например `meddis-spa-bot`.
2. Распакуй архив и загрузи в корень репозитория файлы и папку проекта. Не загружай `.env`.
3. На railway.com войди через GitHub и создай New Project → Deploy from GitHub Repo.
4. Выбери `meddis-spa-bot`. Railway соберёт Dockerfile и запустит `python bot.py`.
5. В сервисе открой Variables и добавь:
   - `BOT_TOKEN` — токен из BotFather
   - `ADMIN_IDS` — твой Telegram ID (получишь командой /myid после первого запуска)
   - `TIMEZONE` — например `Europe/Berlin`
   - `CURRENCY` — `€`
   - `OPEN_HOUR` — `10`
   - `CLOSE_HOUR` — `20`
   - `SLOT_MINUTES` — `30`
   - `DATABASE_PATH` — `/app/data/meddis.sqlite3`
   - `SALON_ADDRESS` — адрес салона
   - `SALON_PHONE` — телефон салона
6. Для сохранения записей между перезапусками добавь Railway Volume к сервису с Mount Path `/app/data`.
7. Нажми Deploy/ Redeploy и открой Deploy Logs. При успешном запуске процесс останется работать.
8. Открой бота в Telegram, нажми Start, отправь `/myid`. Добавь полученный ID в `ADMIN_IDS` в Railway Variables и сделай redeploy.
9. Отправь `/admin`, чтобы открыть панель. Добавь услуги через кнопку «Добавить услугу».

ВАЖНО:
- Токен добавляй только в Railway Variables, не в GitHub и не в сообщения.
- Репозиторий лучше сделать Private.
- Не запускай второй экземпляр бота с тем же токеном одновременно: Telegram long polling допускает только один активный процесс.
- Railway — облачный хостинг; постоянная работа зависит от доступного плана/баланса и лимитов аккаунта. Проверь актуальные условия и стоимость на сайте Railway до включения постоянного сервиса.
