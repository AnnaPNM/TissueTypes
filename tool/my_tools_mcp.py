"""my_tools_mcp — свой инструмент MCP для учебного агента проекта «Типы тканей и экспрессия генов».

Один инструмент: `graph_lint` проверяет заметку графа проекта (notes/, tasks/) на соответствие
онтологии `ontology.yaml`: есть ли `type` и раздел «Связи», известны ли классы и отношения,
подходят ли классы концов связи, не висят ли ссылки, выполняются ли правила онтологии.
Инструмент нужен при работе агента с графом: модель сама не замечает, что связь ведёт не к тому
классу или что у источника нет записи о запросе.

Файл заменил образец `text_lint` из ДЗ 3; сохранены три вещи: типы аргументов, строка
документации, проверка без агента.

Подключение к агенту: этот файл — в `src/` агента, запускающий файл `my-tools-mcp` — в `bin/`,
шесть строк — в `recipes/ai4science.yaml` (см. ASSIGNMENT.md, шаг 2).
Зависимости: пакет `mcp` (стоит в окружении учебного агента) и стандартная библиотека; для
чтения `ontology.yaml` — pyyaml (без него инструмент вернёт ошибку, а `--selftest` работает).

Проверка без агента:  python my_tools_mcp.py --selftest
Вызов из командной строки: python my_tools_mcp.py --lint "notes/Тип 3.md"
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

try:                       # пакет mcp 1.x
    from mcp.server.fastmcp import FastMCP
except ImportError:
    try:                   # пакет mcp 2.x
        from mcp.server.mcpserver import MCPServer as FastMCP
    except ImportError:    # без пакета mcp работают режимы --selftest и --lint
        class FastMCP:     # type: ignore[no-redef]
            def __init__(self, name: str) -> None:
                self.name = name

            def tool(self):
                return lambda f: f

            def run(self) -> None:
                sys.exit("нет пакета mcp: запускайте интерпретатором из окружения учебного агента")

if sys.platform == "win32":  # протокол MCP — UTF-8
    for _stream in (sys.stdin, sys.stdout, sys.stderr):
        try:
            _stream.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        except Exception:
            pass

mcp = FastMCP("my-tools")

LINK = re.compile(r"\[\[([^\]|#]+)")
NOTE_DIRS = ("notes", "tasks")    # где лежат заметки объектов и задач


def _classes(value) -> list:
    return value if isinstance(value, list) else [value]


def _note_class(name: str, root: Path) -> str | None:
    """Класс заметки notes/<name>.md или tasks/<name>.md (поле type:); None, если заметки нет."""
    for sub in NOTE_DIRS:
        p = root / sub / f"{name}.md"
        if p.is_file():
            m = re.search(r"^type:\s*(\S+)", p.read_text(encoding="utf-8", errors="replace"), re.M)
            return m.group(1) if m else ""
    return None


def _project_root(start: Path) -> Path:
    """Папка с ontology.yaml: ищем вверх от файла, иначе текущая папка."""
    for p in [start.resolve().parent, *start.resolve().parents]:
        if (p / "ontology.yaml").is_file():
            return p
    return Path.cwd()


def lint_note(text: str, onto: dict, root: Path = Path(".")) -> list[dict]:
    """Замечания к одной заметке графа: номер строки, найденная строка, что с ней делать."""
    found: list[dict] = []

    def add(line: int, t: str, note: str) -> None:
        found.append({"line": line, "text": t.strip(), "note": note})

    lines = text.splitlines()
    props = onto.get("properties", {})
    meta: dict[str, tuple[int, str]] = {}
    if lines and lines[0].strip() == "---":
        for no, l in enumerate(lines[1:], start=2):
            if l.strip() == "---":
                break
            m = re.match(r"([\w-]+):\s*(.*)$", l)
            if m:
                meta[m.group(1)] = (no, m.group(2).strip())
    if "type" not in meta:
        add(1, lines[0] if lines else "", "нет поля type: во frontmatter")
        return found
    ntype = meta["type"][1]
    if ntype not in onto.get("classes", {}):
        add(meta["type"][0], f"type: {ntype}", f"класса {ntype} нет в ontology.yaml")
    for attr, spec in onto.get("attributes", {}).items():     # допустимые значения атрибутов
        if attr in meta and ntype in _classes(spec["domain"]) and meta[attr][1] not in spec["values"]:
            add(meta[attr][0], f"{attr}: {meta[attr][1]}", f"недопустимое значение {attr}; можно: {spec['values']}")
    new_type_noted = "Новый тип:" in text

    in_rel = has_section = False
    seen: set[str] = set()
    for no, l in enumerate(lines, start=1):
        if l.startswith("## "):
            in_rel = l.strip() == "## Связи"
            has_section = has_section or in_rel
            continue
        m = re.match(r"-\s*([^\s:]+):\s*(.*)$", l.strip()) if in_rel else None
        if not m:
            continue
        prop, rest = m.group(1), m.group(2)
        targets = [t.strip() for t in LINK.findall(rest)]
        if prop == "тип":
            if targets != [ntype]:
                add(no, l, f"тип в «Связях» {targets} не совпадает с type: {ntype}")
            continue
        seen.add(prop)
        if prop not in props:
            if not new_type_noted:
                add(no, l, f"отношения {prop} нет в ontology.yaml: добавьте строку «Новый тип: <почему>»")
            continue
        domain, rng = _classes(props[prop]["domain"]), _classes(props[prop]["range"])
        if ntype not in domain:
            add(no, l, f"{prop} задано для {domain}, а заметка имеет класс {ntype}")
        if not targets:
            add(no, l, f"у {prop} нет ссылки [[…]]")
        for t in targets:
            if rng == ["Файл"]:
                if not (root / t).exists():
                    add(no, l, f"файла {t} нет в проекте")
                continue
            cls = _note_class(t, root)
            if cls is None:
                add(no, l, f"нет заметки для [[{t}]] в notes/ или tasks/")
            elif cls not in rng:
                add(no, l, f"{prop} ведёт к классу {rng}, а {t} имеет класс {cls or 'без type'}")
    if not has_section:
        add(len(lines), "", "нет раздела «## Связи»")
    for r in onto.get("rules", []):
        c = r.get("check") or {}
        if c.get("kind") == "some" and c.get("class") == ntype and c.get("property") not in seen:
            add(1, r["id"], f"правило {r['id']}: {r['text']}")
    return found


@mcp.tool()
def graph_lint(path: str, max_findings: int = 50) -> str:
    """Проверить заметку графа проекта на соответствие онтологии ontology.yaml: есть ли type и
    раздел «Связи», известны ли классы и отношения, подходят ли классы концов связи (domain и
    range), допустимы ли значения атрибутов, существуют ли файлы и заметки, на которые есть
    ссылки, выполняются ли правила онтологии. Вызывать перед коммитом любой новой или
    изменённой заметки в notes/ или tasks/.

    path — путь к заметке .md или к папке notes/ (tasks/) относительно папки проекта.
    max_findings — сколько замечаний вернуть, не больше.
    Возвращает JSON: число замечаний и список {line, text, note}. Только чтение, файлы не меняются.
    """
    f = Path(path).expanduser()
    if not f.exists():
        return json.dumps({"error": f"нет файла {path}"}, ensure_ascii=False)
    root = _project_root(f)
    onto_path = root / "ontology.yaml"
    if not onto_path.is_file():
        return json.dumps({"error": "нет ontology.yaml в корне проекта"}, ensure_ascii=False)
    try:
        import yaml
    except ImportError:
        return json.dumps({"error": "нет пакета pyyaml: pip install pyyaml"}, ensure_ascii=False)
    onto = yaml.safe_load(onto_path.read_text(encoding="utf-8"))
    files = sorted(f.glob("*.md")) if f.is_dir() else [f]
    found = []
    for p in files:
        for item in lint_note(p.read_text(encoding="utf-8", errors="replace"), onto, root):
            found.append({"file": str(p), **item} if f.is_dir() else item)
    return json.dumps({"file": path, "findings": len(found), "items": found[:max_findings]},
                      ensure_ascii=False, indent=1)


def selftest() -> None:
    import tempfile
    onto = {
        "classes": {"Метод": {}, "Источник": {}, "Задача": {}},
        "properties": {
            "описанВ": {"domain": "Метод", "range": "Источник"},
            "хранитсяВ": {"domain": ["Метод", "Источник"], "range": "Файл"},
        },
        "attributes": {"status": {"domain": "Задача", "values": ["открыта", "выполнена"]}},
        "rules": [{"id": "Т1", "text": "каждый метод описан в источнике",
                   "check": {"kind": "some", "class": "Метод", "property": "описанВ", "target": "Источник"}}],
    }
    good = "---\ntype: Метод\n---\n# M\n\n## Связи\n- тип: [[Метод]]\n- описанВ: [[Smith 2020]]\n"
    bad = ("---\ntype: Метод\n---\n# M\n\n## Связи\n- тип: [[Источник]]\n"
           "- описанВ: [[Нет такого]]\n- придумано: [[Smith 2020]]\n- хранитсяВ: [[library/нет.pdf]]\n")
    no_rule = "---\ntype: Метод\n---\n# M\n\n## Связи\n- тип: [[Метод]]\n"
    bad_status = "---\ntype: Задача\nstatus: готово\n---\n# T\n\n## Связи\n- тип: [[Задача]]\n"
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        (root / "notes").mkdir()
        (root / "notes" / "Smith 2020.md").write_text(
            "---\ntype: Источник\n---\n# Smith 2020\n\n## Связи\n- тип: [[Источник]]\n", encoding="utf-8")
        found = lint_note(bad, onto, root)
        notes = " | ".join(x["note"] for x in found)
        assert lint_note(good, onto, root) == [], lint_note(good, onto, root)
        assert "не совпадает с type" in notes, notes
        assert "нет заметки" in notes, notes
        assert "нет в ontology.yaml" in notes, notes
        assert "файла library/нет.pdf" in notes, notes
        assert any("правило Т1" in x["note"] for x in lint_note(no_rule, onto, root))
        assert any("недопустимое значение status" in x["note"] for x in lint_note(bad_status, onto, root))
        assert len(lint_note("# просто текст", onto, root)) == 1
    print("graph_lint: проверки пройдены; пример замечания:", json.dumps(found[0], ensure_ascii=False))


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        selftest()
    elif "--lint" in sys.argv:          # тот же инструмент из командной строки: --lint <файл>
        print(graph_lint(sys.argv[sys.argv.index("--lint") + 1]))
    else:
        mcp.run()
