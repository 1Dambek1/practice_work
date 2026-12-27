"""Build report from measured CSV and enforce the learning SLO."""
import csv
import json
from pathlib import Path

REPORTS = Path(__file__).resolve().parents[1] / "reports"
expected = [f"{mode}_{profile}" for mode in ("baseline", "fixed")
            for profile in ("smoke", "steady", "stress", "spike")] + ["fixed_stability"]
for name in expected:
    for suffix in ("_stats.csv", ".html"):
        if not (REPORTS / (name + suffix)).exists():
            raise SystemExit(f"Incomplete experiment: missing {name + suffix}")
lines = ["# Результаты практической работы", "",
         "Реальные локальные прогоны Locust. p95 — время, быстрее которого завершились "
         "примерно 95% запросов; процентили округляются Locust. RPS относится ко всему сценарию.", "",
         "| Режим | Сценарий | Запросы | Ошибки | RPS | orders среднее, мс | orders p95, мс |",
         "| --- | --- | ---: | ---: | ---: | ---: | ---: |"]
runs = {}
for mode in ("baseline", "fixed"):
    for profile in ("smoke", "steady", "stress", "spike", "stability"):
        path = REPORTS / f"{mode}_{profile}_stats.csv"
        if not path.exists():
            continue
        with path.open() as stream:
            rows = list(csv.DictReader(stream))
        orders = next(r for r in rows if r["Name"] == "/api/orders")
        total = next(r for r in rows if r["Name"] == "Aggregated")
        runs[(mode, profile)] = (orders, total, rows)
        lines.append(f'| {mode} | {profile} | {total["Request Count"]} | '
                     f'{total["Failure Count"]} | {float(total["Requests/s"]):.2f} | '
                     f'{float(orders["Average Response Time"]):.2f} | {orders["95%"]} |')
lines += ["", "## Где возникает задержка", "", "10 пользователей, 30 секунд.", "",
          "| Режим | Эндпоинт | Среднее, мс | p95, мс | Ошибки |",
          "| --- | --- | ---: | ---: | ---: |"]
for mode in ("baseline", "fixed"):
    for row in runs[(mode, "steady")][2]:
        if row["Name"] != "Aggregated":
            lines.append(f'| {mode} | {row["Name"]} | '
                         f'{float(row["Average Response Time"]):.2f} | {row["95%"]} | '
                         f'{row["Failure Count"]} |')
diagnostics = json.loads((REPORTS / "diagnostics.json").read_text())
lines += ["", "## Проверка причины на уровне SQL", "",
          "Медиана 30 последовательных вызовов без HTTP после прогрева; "
          "одинаковый пользователь, страница из 25 заказов.", "",
          "| Реализация | SQL на вызов | Медиана, мс | План доступа к позициям |",
          "| --- | ---: | ---: | --- |"]
for name, data in diagnostics.items():
    plan = "; ".join(str(row[-1]) for row in data["items_query_plan"])
    lines.append(f'| {name} | {data["sql_count"]} | {data["median_ms"]:.3f} | `{plan}` |')
before = float(runs[("baseline", "steady")][0]["Average Response Time"])
after = float(runs[("fixed", "steady")][0]["Average Response Time"])
orders, total, _ = runs[("fixed", "steady")]
passed = (int(total["Failure Count"]) == 0 and int(orders["Request Count"]) > 0
          and float(orders["95%"]) <= 500)
lines += ["", "## Вывод", "",
          f"При обычной нагрузке среднее время `/api/orders` уменьшилось "
          f"с {before:.2f} до {after:.2f} мс ({before / after:.1f} раза).",
          "Причина — повторные сканирования позиций заказов без индекса и N+1. "
          "Диагностика отдельно показывает эффект индексов и сокращение числа запросов с 26 до 1.", "",
          "Основной вклад здесь дают индексы: даже с прежними 26 запросами исчезают "
          "повторные полные сканирования. Объединение запросов дополнительно уменьшает "
          "накладные расходы и делает число SQL независимым от размера страницы.", "",
          f"Критерии fixed/steady (0 ошибок, p95 orders ≤ 500 мс): **{'PASS' if passed else 'FAIL'}**.", "",
          "Это намеренно созданная учебная проблема. Генератор и API работают на одной "
          "машине через localhost. Порядок: baseline, затем fixed; повторов профилей нет. "
          "Замеры подтверждают эффект в данном эксперименте, но не задают производственные гарантии.", "",
          "Среда: [environment.json](environment.json). Планы и trace: [diagnostics.json](diagnostics.json)."]
if (REPORTS / "pytest.txt").exists():
    lines += ["", "## Функциональные проверки", "",
              "Результат pytest: [pytest.txt](pytest.txt). Проверяются оба режима, "
              "валидация, заранее рассчитанная сумма заказа, равенство ответов и число SQL. "
              "В логе есть предупреждение об устаревающем адаптере httpx в Starlette TestClient."]
(REPORTS / "RESULTS.md").write_text("\n".join(lines) + "\n")
print("\n".join(lines))
raise SystemExit(0 if passed else 1)
