# note-link-lint

Find broken links, missing headings, orphan notes and repeated titles in a folder of Markdown notes.

## Quick start

You need Python 3.10 or newer. There is nothing to install.

```
git clone https://github.com/Souradip121/note-link-lint
cd note-link-lint
python linklint.py sample --suggest
python -m unittest -v
```

On some systems the command is `python3` instead of `python`.

To check your own notes, pass their folder:

```
python linklint.py path/to/notes
python linklint.py path/to/notes --json
```

## Example

`python linklint.py sample --suggest` prints:

```
daily/tuesday.md:1: warning: duplicate-title: title "Weekly log" is also used in daily/monday.md
daily/tuesday.md:1: warning: orphan: no other note links here
index.md:5: error: broken-link: cannot find "Setpu"
  did you mean: setup
index.md:6: error: missing-heading: no heading "instal" in guides/setup.md
  did you mean: install
index.md:7: error: broken-link: cannot find "plans/2023.md"
4 notes, 3 errors, 2 warnings
```

The exit code is 1 if there are errors, 0 if there are none (warnings are fine), and 2 if the command is used wrongly or a file cannot be read.

## How it works

- It walks the folder, skips hidden folders, and reads every `.md` and `.markdown` file as UTF-8.
- Fenced code blocks and inline code are ignored.
- Wikilinks match file names in any folder, ignoring case. A note in the same folder wins.
- Relative links must match the path exactly, including case. A leading `/` means the notes folder.
- Headings are compared as GitHub style anchors, so `[[Note#My heading]]` and `note.md#my-heading` both work.
- A title is the front matter `title`, or the first `#` heading, or the file name.
- Notes named `index` or `README` are never reported as orphans.
- `--suggest` uses `difflib` from the standard library to find close names.

## What it does not do

- It does not change your files.
- It does not check web links.
- It does not check block references such as `[[Note#^abc]]`, only that the note exists.
- It does not read reference style links (`[text][id]`), HTML links or HTML anchors.
- It does not see headings underlined with `===` or `---`.
- It does not treat indented text as code. Use fences for code blocks.

## Credits

Made by Souradip Pal ([@Souradip3000](https://x.com/Souradip3000))

MIT licence
