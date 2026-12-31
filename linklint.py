"""Find broken links, missing headings, orphan notes and repeated titles in Markdown notes."""
import argparse
import difflib
import json
import os
import posixpath
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from urllib.parse import unquote

NOTE_SUFFIXES = (".md", ".markdown")
ENTRY_NAMES = ("index", "readme")  # never reported as orphans

FENCE = re.compile(r"^[\s>]*(?:[-*+]\s+|\d+[.)]\s+)?(`{3,}|~{3,})(.*)$")
INLINE_CODE = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)")
HEADING = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.*?)(?:[ \t]+#+)?[ \t]*$")
WIKILINK = re.compile(r"(?<!\\)\[\[([^\[\]]+)\]\]")
RELATIVE_LINK = re.compile(
    r"""\]\(\s*(<[^<>]*>|(?:[^\s()]|\([^\s()]*\))+)"""
    r"""(?:\s+(?:"[^"]*"|'[^']*'|\([^)]*\)))?\s*\)"""
)
EXTERNAL = re.compile(r"^(?:[A-Za-z][A-Za-z0-9+.\-]*:|//)")


@dataclass
class Link:
    line: int
    is_wiki: bool
    target: str


@dataclass
class Note:
    path: str  # relative to the notes folder, with forward slashes
    title: str = ""
    anchors: list = field(default_factory=list)
    links: list = field(default_factory=list)


@dataclass
class Problem:
    path: str
    line: int
    level: str
    rule: str
    message: str
    suggestions: list = field(default_factory=list)


def plain_text(text):
    """Replace links inside a heading with the text a reader sees."""
    text = WIKILINK.sub(lambda match: match[1].split("|")[-1], text)
    return re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text).strip()


def slugify(text):
    """Turn heading text into a GitHub style anchor."""
    return re.sub(r"[^\w\- ]", "", text.strip().lower()).replace(" ", "-")


def without_suffix(path):
    return posixpath.splitext(path)[0]


def read_front_matter(lines):
    """Return (number of front matter lines, title or empty string)."""
    if lines[0].rstrip() != "---":
        return 0, ""
    title = ""
    for index, line in enumerate(lines[1:], 1):
        if line.rstrip() in ("---", "..."):
            return index + 1, title
        if line.startswith("title:"):
            title = line[len("title:"):].strip().strip("\"'")
    return 0, ""  # never closed, so it is not front matter


def parse_note(path, text):
    """Collect the title, heading anchors and links of one note."""
    lines = text.split("\n")
    skip, title = read_front_matter(lines)
    note = Note(path, title)
    fence = ""
    for number, line in enumerate(lines[skip:], skip + 1):
        mark = FENCE.match(line)
        if fence:
            if mark and mark[1].startswith(fence) and not mark[2].strip():
                fence = ""
            continue
        if mark and not (mark[1][0] == "`" and "`" in mark[2]):
            fence = mark[1]
            continue
        heading = HEADING.match(line)
        if heading and heading[2]:
            words = plain_text(heading[2])
            if not note.title and len(heading[1]) == 1:
                note.title = words
            base = anchor = slugify(words)
            count = 0
            while anchor in note.anchors:  # repeated headings get -1, -2, ...
                count += 1
                anchor = f"{base}-{count}"
            note.anchors.append(anchor)
        visible = INLINE_CODE.sub(lambda match: " " * len(match[0]), line)
        for match in WIKILINK.finditer(visible):
            target = match[1].split("|")[0].rstrip("\\").strip()
            note.links.append(Link(number, True, target))
        for match in RELATIVE_LINK.finditer(visible):
            target = match[1].strip("<>")
            if target and not EXTERNAL.match(target):
                note.links.append(Link(number, False, target))
    note.title = note.title or posixpath.basename(without_suffix(path))
    return note


class NoteFolder:
    """All notes and files below one folder."""

    def __init__(self, root):
        self.root = Path(root)
        self.files, self.entries = [], {"."}
        self.notes, self.wiki_index = {}, {}
        for folder, dirs, names in os.walk(self.root):
            dirs[:] = sorted(name for name in dirs if not name.startswith("."))
            base = Path(folder)
            self.entries.update((base / d).relative_to(self.root).as_posix() for d in dirs)
            for name in sorted(names):
                if (base / name).is_file():
                    self.add_file(base / name)

    def add_file(self, full_path):
        path = full_path.relative_to(self.root).as_posix()
        self.files.append(path)
        self.entries.add(path)
        names = [path]
        if path.lower().endswith(NOTE_SUFFIXES):
            text = full_path.read_text(encoding="utf-8-sig", errors="replace")
            self.notes[path] = parse_note(path, text)
            names.append(without_suffix(path))
        for name in names:  # "a/b/c" can be linked as "c", "b/c" or "a/b/c"
            parts = name.lower().split("/")
            for start in range(len(parts)):
                self.wiki_index.setdefault("/".join(parts[start:]), []).append(path)

    def find_wiki(self, source, name):
        """Return the path a wikilink points to, or None."""
        here = posixpath.dirname(source)
        if name.startswith(("./", "../")):
            name = posixpath.normpath(posixpath.join(here, name))
        matches = self.wiki_index.get(name.lstrip("/").lower(), [])
        return min(matches, default=None, key=lambda path: (
            posixpath.dirname(path) != here, path not in self.notes, path.count("/"), path))

    def find_relative(self, source, target):
        """Return the path a relative link points to, or None."""
        start = "" if target.startswith("/") else posixpath.dirname(source)
        path = posixpath.normpath(posixpath.join(start, target.lstrip("/")))
        if path in self.entries:
            return path
        # Hidden files and files outside the folder were not listed, so ask the disk.
        outside = any(part.startswith(".") for part in path.split("/"))
        return path if outside and (self.root / path).exists() else None

    def name_choices(self, source, link, name):
        """List names that could replace a broken link target."""
        if not link.is_wiki:
            here = posixpath.dirname(source) or "."
            return [posixpath.relpath(path, here) for path in self.files]
        paths = [without_suffix(path) for path in self.notes]
        return paths if "/" in name else [posixpath.basename(path) for path in paths]


def close_matches(word, choices):
    by_lower = {choice.lower(): choice for choice in choices}
    return [by_lower[key] for key in difflib.get_close_matches(word.lower(), by_lower, cutoff=0.7)]


def check_link(folder, note, link, suggest):
    """Return (linked path or None, problem or None)."""
    name, _, heading = link.target.partition("#")
    if link.is_wiki:
        heading = heading.rstrip("#").split("#")[-1]  # [[Note#Part#Section]]
    else:
        name, heading = unquote(name), unquote(heading)
    name = name.strip()
    find = folder.find_wiki if link.is_wiki else folder.find_relative
    path = find(note.path, name) if name else note.path
    if path is None:
        found = close_matches(name, folder.name_choices(note.path, link, name)) if suggest else []
        return None, Problem(note.path, link.line, "error", "broken-link",
                             f'cannot find "{name}"', found)
    target = folder.notes.get(path)
    if target and heading and not heading.startswith("^"):
        anchor = slugify(heading)
        if anchor not in target.anchors:
            found = close_matches(anchor, target.anchors) if suggest else []
            return path, Problem(note.path, link.line, "error", "missing-heading",
                                 f'no heading "{heading}" in {path}', found)
    return path, None


def lint(root, suggest=False):
    """Return (number of notes, sorted list of problems)."""
    folder = NoteFolder(root)
    problems, linked, titles = [], set(), {}
    for path, note in sorted(folder.notes.items()):
        for link in note.links:
            target, problem = check_link(folder, note, link, suggest)
            if target != path:
                linked.add(target)
            if problem:
                problems.append(problem)
        first = titles.setdefault(note.title.casefold(), path)
        if first != path:
            problems.append(Problem(path, 1, "warning", "duplicate-title",
                                    f'title "{note.title}" is also used in {first}'))
    for path in folder.notes:
        stem = posixpath.basename(without_suffix(path)).lower()
        if path not in linked and stem not in ENTRY_NAMES:
            problems.append(Problem(path, 1, "warning", "orphan", "no other note links here"))
    problems.sort(key=lambda p: (p.path, p.line, p.rule, p.message))
    return len(folder.notes), problems


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", help="folder of Markdown notes")
    parser.add_argument("--json", action="store_true", help="print the report as JSON")
    parser.add_argument("--suggest", action="store_true", help="show close matches")
    args = parser.parse_args(argv)
    if not Path(args.folder).is_dir():
        parser.error(f"not a folder: {args.folder}")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        count, problems = lint(args.folder, args.suggest)
    except OSError as error:
        print(f"linklint: {error}", file=sys.stderr)
        return 2
    errors = sum(problem.level == "error" for problem in problems)
    warnings = len(problems) - errors
    if args.json:
        report = {"notes": count, "errors": errors, "warnings": warnings,
                  "problems": [asdict(problem) for problem in problems]}
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        for p in problems:
            print(f"{p.path}:{p.line}: {p.level}: {p.rule}: {p.message}")
            if p.suggestions:
                print("  did you mean: " + ", ".join(p.suggestions))
        print(f"{count} notes, {errors} errors, {warnings} warnings")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
