**Педагогический профиль класса | ST**

MVP помогает подготовить проверочную работу для 5–9 классов, выдать задание ученикам и по результатам выбрать материал для повторения. В учебной базе есть математика, русский язык, история и биология. Сценарий запускается локально на вымышленных данных.

1. Распакуйте архив и откройте терминал в папке, где лежат этот файл и `requirements.txt`. Установите Python 3.12. Затем выполните команды для вашей системы.

   Windows, PowerShell:

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   Copy-Item .env.example .env
   .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
   ```

   macOS или Linux:

   ```bash
   python -m venv .venv
   .venv/bin/python -m pip install -r requirements.txt
   cp .env.example .env
   .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
   ```

   Если предпочтительнее Docker с PostgreSQL, скопируйте `.env.example` в `.env` и выполните `docker compose up --build`. Этот Compose предназначен для локальной демонстрации. Порт приложения привязан к 127.0.0.1, порт БД наружу не подключён. Команда `docker compose down` остановит сервисы и сохранит том.

2. Откройте [http://127.0.0.1:8000](http://127.0.0.1:8000) и выберите «Попробовать демо». На странице входа доступны быстрые кнопки ролей и вход по почте/паролю. Демо-пароль для всех ролей: `Demo2026!`. Учитель: `teacher@mvp-demo.invalid`; администратор школы: `deputy@mvp-demo.invalid`; ученики: `student1@mvp-demo.invalid` … `student5@mvp-demo.invalid`. Эти тестовые учётные записи доступны только при `APP_ENV=demo`; не используйте их в рабочем контуре. В конструкторе выберите математику и 7 «А», введите тему «Действия с дробями» и загрузите [docs/demo.txt](docs/demo.txt). Поставьте отметку о добровольной самооценке. Режим `mock` создаст готовый демонстрационный комплект по дробям, по другим темам откроет редактируемый шаблон.

3. Измените формулировку вопроса и настройки теста, затем сохраните новую версию. Осмотрите её в предпросмотре, при необходимости откройте полноэкранный режим. Скачайте бланк в PDF или DOCX. После проверки заданий выдайте комплект и скопируйте личные ссылки. Для ученика доступна только его ссылка, она также появится в кабинете. Сменить демонстрационную роль можно через «Выйти». Результаты всех пяти вымышленных учеников последовательно заполните через их кабинеты.

4. Вернитесь в кабинет учителя и откройте отчёт опубликованной версии. Повторите вход с ролью администратора школы для школьной сводки. Отчёт и бланк теста сохраняются в PDF и DOCX. [Скринкаст](docs/screencast.mp4), [карточка прототипа](docs/card.xlsx), [продуктовое обоснование](docs/product.pdf), [техническое описание](docs/technical.md), [презентация](https://chatgpt.com/space/page_0a129e8f13f08191a8eb873cee0a3051) и [доска Holst](https://app.holst.so/share/b/621fe462-5cb6-477a-8d07-99698c8b9500) относятся к этому проекту.

5. Для режима OrcaRouter заполните `.env` на сервере и перезапустите приложение. Для проверки используйте только публичный учебный материал.

   ```dotenv
   AI_MODE=live
   OPENAI_BASE_URL=https://api.orcarouter.ai/v1
   OPENAI_MODEL=orcarouter/auto
   OPENAI_API_KEY=
   ```

   После знака `=` в последней строке укажите действующий секрет из кабинета OrcaRouter. Пустое или замаскированное значение приводит к остановке запуска в режиме `live`. Доступ к модели через HTTP проверяется отдельно командой `python -m app.smoke_ai` из активного окружения. Один запуск отправит один запрос с синтетическим примером и может расходовать баланс OrcaRouter. Для запуска без обращения к поставщику верните `AI_MODE=mock`.

6. Для проверки установите `requirements-dev.txt` и выполните `python -m pytest -q`. Для проверки PostgreSQL задайте `TEST_DATABASE_URL` со строкой подключения к новой пустой тестовой базе. Проверку зависимостей можно повторить через `python -m pip_audit -r requirements.txt` после установки `pip-audit`. Доступность приложения проверяется по [http://127.0.0.1:8000/health](http://127.0.0.1:8000/health).

7. Для GitHub создайте закрытый пустой репозиторий. Из корня распакованного проекта выполните команды, подставив свои имя владельца и имя репозитория.

   ```bash
   git init -b main
   git add .
   git status --short
   git diff --cached --stat
   git commit -m "Prepare Pedprofile MVP"
   git remote add origin https://github.com/OWNER/REPOSITORY.git
   git push -u origin main
   ```

   В коммит входят исходники, подготовленный учебный корпус и демонстрационные материалы. Файл `.env`, базы с рабочими данными, загруженные файлы и исходные архивы исключены. GitHub хранит код. Для открытия сайта требуется запущенный сервер Python или Docker. Статический GitHub Pages для этой сборки не подходит.

Для отдельного тестового окружения без демонстрационного входа используйте `APP_ENV=local`. Создайте школьные записи последовательно. Пароль CLI запрашивает интерактивно.

```bash
python -m app.admin init
python -m app.admin class 1 7 "7 А"
python -m app.admin user 1 teacher teacher@example.org "Учитель"
python -m app.admin user 1 deputy deputy@example.org "Завуч"
python -m app.admin user 1 student student@example.org "Ученик"
python -m app.admin teach teacher@example.org 1 "Математика"
python -m app.admin enroll student@example.org 1
```

Подставьте фактический ID класса после команды `class`. Для HTTPS-контура задайте `APP_ENV=production`, `DATABASE_URL` PostgreSQL, уникальный `SECRET_KEY` длиной от 40 символов и точный `APP_ALLOWED_HOSTS`. Секрет можно создать командой `python -c "import secrets; print(secrets.token_urlsafe(48))"` и сохранить в закрытой конфигурации сервера. Для этой сборки используйте один процесс Uvicorn за HTTPS-прокси. Перед первым школьным пилотом выполните проверки из [технического описания](docs/technical.md).


Данные для входа в систему:
1. Учитель
Электронная почта: teacher@mvp-demo.invalid

2. Администратор школы
Электронная почта: deputy@mvp-demo.invalid

3. Ученик
Электронная почта: student1@mvp-demo.invalid

! Общий пароль для всех демо-аккаунтов: Demo2026!
