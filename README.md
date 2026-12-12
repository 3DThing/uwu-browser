# UwU Browser для Wayland

## Интернет и вкладки

После сборки запустите **`target/release/uwu-browser`** или `scripts/lab gtk4 online`. Оставьте оба исполняемых файла, scripts и локальные библиотеки target/usr в каталоге проекта. Нужен сеанс Wayland.

По решению владельца интернет включён по умолчанию до завершения P0. В этом режиме bubblewrap использует сеть хоста, включая доступ к локальной сети. WebKit SiteIsolation экспериментален, ISO-01 остаётся открытым. Не вводите личные данные и пароли. Профиль временный и общий для вкладок окна. Загрузки файлов, всплывающие окна и запросы разрешений блокируются. Вкладки и введённый текст после закрытия не восстанавливаются.

Введите адрес или поисковый запрос и нажмите Enter. Поиск выполняет Google. Адрес без схемы открывается по HTTPS. Каждая вкладка получает отдельный WebView при первой навигации.

| Клавиши | Действие |
|---|---|
| Ctrl+T / Ctrl+W | Создать / закрыть вкладку |
| Ctrl+Tab / Ctrl+Shift+Tab | Следующая / предыдущая вкладка |
| Ctrl+L | Выделить адрес |
| Alt+← / Alt+→ | Назад / вперёд |
| Ctrl+R / F5 | Обновить |
| Esc | Остановить загрузку |

Автоматическая проверка `scripts/lab gtk4 online-test` открывает окно и обращается к https://example.org/. Для неё нужна сеть.

## Автономный стенд E0

Команда `scripts/lab gtk4 local` оставляет сеть изолированной. Решения по движку см. в [ADR](docs/browser-engine-adr.md). Этот режим открывает одно окно без автоматического тестирования и замеров. На старте WebView отсутствует. Выберите статью, форму или аудио. В меню «Страницы» можно сменить документ без сброса истории. «На старт» завершает временный сеанс и очищает историю. Содержимое формы не восстанавливается. Используйте только синтетический текст.

| Клавиши | Действие |
|---|---|
| Ctrl+L | Выбрать локальную страницу |
| Alt+← / Alt+→ | Назад / вперёд |
| Ctrl+R | Загрузить заново |
| Esc | Остановить загрузку |

Внешние сайты недоступны. На стенде нет штатного подключения PipeWire, поэтому вывод звука не гарантирован.

## Сборка из корня проекта

Нужны Rust edition 2024, GTK ≥ 4.10, WebKitGTK API 6.0 ≥ 2.52, pkg-config, Wayland. На Arch для сравнения также нужны gtk3, webkit2gtk-4.1 и компилятор C. Стенд использует bash, Python 3, bubblewrap с вложенными user namespaces, D-Bus и /dev/dri. На машине без системного webkitgtk-6.0 выполните scripts/local-webkit при наличии совместимых системных библиотек Arch. Команда проверяет подпись пакета и распаковывает его под target. После cargo clean повторите её.

~~~bash
source env.sh
cargo fmt --all -- --check
cargo check --locked
cargo test --locked
cargo clippy --locked --all-targets -- -D warnings
cargo build --locked --release
~~~

### Отдельные сравнительные проверки

Эти команды запускают стенд с автоматическими сценариями. Для интерактивного режима они не нужны.

~~~bash
cc -O2 -Wall -Werror apps/browser/benchmarks/gtk3.c -o target/gtk3 $(pkg-config --libs --cflags webkit2gtk-4.1)
scripts/lab gtk4
scripts/lab gtk4 probe
scripts/lab gtk4 isolation-shared # отдельный эксперимент SharedWorker
scripts/lab gtk4 isolation-history # история и BFCache
scripts/lab gtk4 isolation-service # Service Worker и временный профиль
scripts/lab gtk4 isolation-psl # регистрируемые домены и origin
scripts/lab gtk4 isolation-redirect # межсайтовые редиректы
scripts/lab gtk4 isolation-session # разделение данных двух временных сессий
scripts/lab gtk4 isolation-storage # IndexedDB и CacheStorage
scripts/lab gtk4 isolation-dns # наблюдение DNS-кэша двух сессий
scripts/lab gtk4 isolation-tls # TLS 1.2 и неверный сертификат (openssl)
scripts/lab gtk4 isolation-ipc # категории ресурсов и baseline процессов
scripts/lab gtk4 privacy
scripts/lab gtk3
scripts/lab gtk3 probe
scripts/lab chromium probe
~~~

Для ручной проверки ввода и отрисовки см. [методику](apps/browser/benchmarks/README.md). Запускайте только через scripts/lab. Успешный выход probe означает завершение сценария. Изоляцию оценивают отдельно.

## Оформление и видео

При запуске сетевого окна scripts/integration-theme.py считывает выбранную тему PinkPie из настроек UwU OS. Внутрь передаются четыре RGB-цвета. Запасная палитра — ShadowPink. Вкладки и кнопки окна находятся в одной панели. Ссылки на новое окно по клику открываются во вкладке.

Для H.264/AAC на Arch нужен gst-libav. При его отсутствии выполните scripts/local-media из корня проекта после сборки и после cargo clean. Подписанный пакет распаковывается в target/media. Нужны также системные плагины GStreamer base и good, включая парсеры видео. В сетевом режиме и media-test доступен сокет PulseAudio совместимого сервера, если он существует. Он расширяет доступ процессов стенда к аудиосерверу. Запросы сайтов на микрофон и камеру остаются запрещены.

Команда scripts/lab gtk4 media-test требует ffmpeg с libx264. Она создаёт короткий синтетический фрагмент MP4 и проверяет MediaSource, смену кадров, прокрутку и iframe srcdoc в отдельном сетевом пространстве имён. Звук в тесте выключен.

При запуске браузер определяет светлый или тёмный режим по цвету фона UwU OS и передаёт его WebKit через GTK. Сайты могут учитывать его через CSS prefers-color-scheme. После смены системной темы перезапустите браузер. Собственный выбор темы на сайте может иметь приоритет.

## Анализ изоляции без запуска браузера

~~~bash
python3 scripts/test_analyze_isolation.py
python3 scripts/test_session_evidence.py
python3 scripts/test_storage_evidence.py
PYTHONPATH=apps/browser/benchmarks:scripts python3 scripts/test_dns.py
PYTHONPATH=apps/browser/benchmarks:scripts python3 scripts/test_tls.py
PYTHONPATH=apps/browser/benchmarks python3 scripts/test_ipc_evidence.py
scripts/analyze-isolation probe docs/results/gtk4-probe.jsonl
scripts/analyze-isolation isolation docs/results/isolation.jsonl
~~~

PASS — раздельные CPU-метки в одном опыте, FAIL — общая метка, UNKNOWN — недостаточно доказательств. Исторические файлы используют только PID, новый формат включает время запуска. Результат не закрывает ISO-01. Для новых отчётов см. [методику](apps/browser/benchmarks/README.md).

Для одного выбранного прогона после сборки: `mkdir -p target; scripts/check-isolation isolation-ipc target/ipc-run-1`. Обёртка сохраняет сырые журналы и отчёт, не запускает серию. PASS инвентаризации не подтверждает защищённость внутреннего IPC.
