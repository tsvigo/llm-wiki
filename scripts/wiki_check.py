"""Проверка структуры LLM Wiki без записи, сети и вызова модели."""

from pathlib import Path
import re
import sys


LINK = re.compile(r"\[\[([^\]\n]+)\]\]")
ROOT = Path(__file__).resolve().parent.parent
WIKI = "02_БАЗА_ИИ/"
INDEX = WIKI + "INDEX.md"
LOG = WIKI + "LOG.md"


def targets(text):
    """Извлечь пути, убрав подпись и якорь заголовка."""
    return [value.split("|", 1)[0].split("#", 1)[0].strip()
            for value in LINK.findall(text)]


def resolve(target, pages):
    """Пути от корня или единственное короткое имя; неоднозначность — ошибка."""
    name = target if target.endswith(".md") else target + ".md"
    if name in pages:
        return [name]
    if "/" in target:
        return []
    return [page for page in pages if Path(page).name == name]


def check(pages):
    errors = []
    inbound = {page: set() for page in pages}
    indexed = set()
    for page, content in pages.items():
        for target in targets(content):
            if not target:
                continue  # Якорь внутри текущей страницы.
            found = resolve(target, pages)
            if len(found) != 1:
                reason = "не найдена" if not found else "неоднозначна"
                errors.append(f"{page}: ссылка {target!r} {reason}")
                continue
            destination = found[0]
            if destination != page:
                inbound[destination].add(page)
            if page == INDEX:
                indexed.add(destination)
    for page, content in pages.items():
        if not page.startswith(WIKI) or page in (INDEX, LOG):
            continue
        if page not in indexed:
            errors.append(f"{page}: статья отсутствует в INDEX")
        if not inbound[page]:
            errors.append(f"{page}: нет входящих ссылок")
        if page.startswith(WIKI + "Источники/"):
            if not re.search(r"https?://|\[[^\]\n]+\]\([^)\n]+\)", content):
                errors.append(f"{page}: нет ссылки на первичный материал")
    for required in (INDEX, LOG, "AGENTS.md", "README.md", "STATUS.md"):
        if required not in pages:
            errors.append(f"Отсутствует обязательный файл: {required}")
    return errors


def main():
    # Читаем только разделы базы; скрытые каталоги и внешние ссылки пропускаем.
    paths = [ROOT / name for name in ("README.md", "AGENTS.md", "CLAUDE.md", "STATUS.md")]
    for name in ("01_МОЁ", "02_БАЗА_ИИ", "03_ВХОДЯЩИЕ", "docs"):
        paths.extend((ROOT / name).rglob("*.md"))
    pages = {}
    for path in paths:
        if not path.exists():
            continue
        if path.is_symlink() or ROOT not in path.resolve().parents:
            raise ValueError(f"Не допускается внешняя или символьная ссылка: {path}")
        if any(part.startswith(".") for part in path.relative_to(ROOT).parts):
            continue
        pages[path.relative_to(ROOT).as_posix()] = path.read_text(encoding="utf-8")
    errors = check(pages)
    if errors:
        print("\n".join(errors))
        return 1
    print(f"Проверено Markdown-файлов: {len(pages)}. Структурных ошибок не найдено.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
