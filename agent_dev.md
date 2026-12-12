# Журнал
E0. Исходно три документа, без Git, кода, CI, тем и примеров UwU OS. Портал gtk установлен. SECURITY.md указывает на исходный SECURITY(2).md. Отдельный Cargo workspace с виртуальным корнем. Временная установка API 6.0 под target.

## 12.12.2026 · E0
- 6adae12 — самостоятельный Cargo workspace. Код в apps/browser/src/main.rs, контроллер и синтетика в apps/browser/benchmarks. Скрипты в scripts/. Внешние адреса отключены.
- 8639620 — WebContext на сеанс, отдельный эксперимент SiteIsolation. Исправлено преждевременное подтверждение закрытия через уведомление об уничтожении. Применён gtk4 v4_10 и glib-unix с обычными features. Сборка через source env.sh.
- До остановки выполнены cargo fmt --all -- --check, cargo check --locked, cargo clippy --locked --all-targets -- -D warnings, cargo test --locked (1 тест успешен), cargo build --release --locked. GTK3 собран отдельно через cc. Стенд Wayland реально запускался. Детали в docs/browser-engine-adr.md и docs/performance.md.
- Владелец остановил прогоны. Не запускать новые тесты или замеры до его указания. scripts/verify-results рассчитан на полную серию и не запускался. Анализ неполной серии доступен через scripts/summary.
- Следующий открытый пункт ISO-01 в TASKS.md. Доказательств для допуска штатного WebKitGTK нет. Не менять семейство движка самостоятельно.
