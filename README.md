# UwU Browser для Wayland

Исследовательская сборка E0 для синтетических документов. Произвольные адреса не принимаются. Зависимостей от исходников UwU OS нет. Решения по движку и ограничения см. в [ADR](docs/browser-engine-adr.md).

## Интерактивный запуск

После сборки откройте **`target/release/uwu-browser`** из файлового менеджера или выполните `scripts/lab gtk4 local` из корня проекта. Файл `uwu-browser-ui` является внутренним компонентом. Оба файла должны оставаться внутри проекта вместе со scripts и локальными библиотеками в target/usr, если WebKitGTK 6.0 не установлен в системе. Этот режим открывает одно окно без автоматического тестирования и замеров. На старте WebView отсутствует. Выберите статью, форму или аудио. В меню «Страницы» можно сменить документ без сброса истории. «На старт» завершает временный сеанс и очищает историю. Содержимое формы не восстанавливается. Используйте только синтетический текст.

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
scripts/lab gtk4 privacy
scripts/lab gtk3
scripts/lab gtk3 probe
scripts/lab chromium probe
~~~

Для ручной проверки ввода и отрисовки см. [методику](apps/browser/benchmarks/README.md). Запускайте только через scripts/lab. Успешный выход probe означает завершение сценария. Изоляцию оценивают отдельно.
