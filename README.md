# LapkiVet

Краткий pet-project ветеринарной клиники на Flask + SQLite:
- публичный сайт;
- форма записи на прием;
- админ-панель для управления контентом.

## Функционал

- Публичные разделы: обложка, акции, услуги, запись, контакты.
- Динамическая загрузка данных через API (`/api/services`, `/api/promotions`, `/api/gallery`, `/api/contacts`).
- Форма записи в БД (`/api/appointments`).
- Автоопределение региона по номеру телефона на фронтенде.
- Защита от мусорных заявок на сервере:
  - rate-limit по IP (частые запросы блокируются);
  - блок повторной идентичной заявки в коротком интервале.
- Админ API (через токен):
  - авторизация;
  - управление услугами, акциями, галереей, контактами;
  - просмотр/обновление/удаление записей;
  - базовая статистика.

## Стек

- Python 3.10+
- Flask
- SQLite (встроен в Python)
- HTML/CSS/Vanilla JS

## Структура проекта

- `server.py` — backend и API на Flask.
- `index.html` — публичная страница.
- `admin.html` — админ-интерфейс.
- `style.css` — стили.
- `db/lapkivet.db` — SQLite база.

## Установка и запуск

1. Создайте и активируйте виртуальное окружение (рекомендуется):

Windows (PowerShell):
```powershell
py -3 -m venv .venv
.venv\Scripts\Activate.ps1
```

2. Установите зависимости:

```powershell
pip install -r requirements.txt
```

3. Запустите сервер:

```powershell
py -3 server.py
```

После запуска:
- сайт: [http://localhost:5000](http://localhost:5000)
- админка: [http://localhost:5000/admin](http://localhost:5000/admin)

## Админ-доступ

- Пароль входа в админку: `admin123`
- После логина фронтенд получает токен и отправляет его в заголовке `X-Admin-Token`.

## API (кратко)

Публичные:
- `GET /api/services`
- `GET /api/promotions`
- `GET /api/gallery`
- `GET /api/contacts`
- `POST /api/appointments`

Админ:
- `POST /api/admin/login`
- `GET /api/admin/appointments`
- `PATCH /api/admin/appointments/<id>`
- `DELETE /api/admin/appointments/<id>`
- `GET/POST/PATCH/DELETE` для `services`, `promotions`, `gallery`, `contacts`
- `GET /api/admin/stats`

## Requirements

См. `requirements.txt`.

Минимально:
- `Flask`

## Примечания

- База создается/инициализируется автоматически при первом запуске.
- Для продакшена нужен WSGI-сервер (например, gunicorn/waitress), reverse proxy и хранение секретов вне кода.
