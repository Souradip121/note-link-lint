import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

import linklint

HERE = Path(__file__).resolve().parent
SAMPLE = str(HERE / "sample")


def run_main(*args):
    """Run the program and return (exit code, printed text)."""
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        code = linklint.main(list(args))
    return code, output.getvalue()


class LinkLintTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def found(self, rule, suggest=False):
        """Return the problems of one rule."""
        problems = linklint.lint(self.root, suggest)[1]
        return [problem for problem in problems if problem.rule == rule]

    def test_sample_output_matches_readme(self):
        code, output = run_main(SAMPLE, "--suggest")
        readme = (HERE / "README.md").read_text(encoding="utf-8")
        self.assertEqual(code, 1)
        self.assertIn(output.strip(), readme)

    def test_json_output(self):
        code, output = run_main(SAMPLE, "--json")
        report = json.loads(output)
        self.assertEqual(code, 1)
        self.assertEqual((report["notes"], report["errors"], report["warnings"]), (4, 3, 2))
        self.assertEqual(len(report["problems"]), 5)
        self.assertEqual(report["problems"][0]["rule"], "duplicate-title")

    def test_warnings_alone_exit_zero(self):
        self.write("alone.md", "# Alone\n")
        code, output = run_main(str(self.root))
        self.assertEqual(code, 0)
        self.assertIn("orphan", output)

    def test_missing_folder_exits_two(self):
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as caught:
                linklint.main([str(self.root / "nowhere")])
        self.assertEqual(caught.exception.code, 2)

    def test_wikilinks_ignore_case_and_folder(self):
        self.write("index.md", "[[my note]] [[sub/My Note|alias]] [[pic.png]] [[gone]]\n")
        self.write("sub/My Note.md", "text\n")
        self.write("img/pic.png", "")
        messages = [problem.message for problem in self.found("broken-link")]
        self.assertEqual(messages, ['cannot find "gone"'])

    def test_wikilink_prefers_same_folder(self):
        self.write("a/index.md", "[[log#Here]]\n")
        self.write("a/log.md", "## Here\n")
        self.write("log.md", "## Other\n")
        self.assertEqual(self.found("missing-heading"), [])

    def test_relative_links(self):
        self.write("a/index.md", "[1](../b%20c.md) [2](<../b c.md>) [3](/a/) "
                                 '[4](https://example.com) [5](no.md "title")\n')
        self.write("b c.md", "text\n")
        messages = [problem.message for problem in self.found("broken-link")]
        self.assertEqual(messages, ['cannot find "no.md"'])

    def test_relative_links_are_case_sensitive(self):
        self.write("index.md", "[x](Note.md)\n")
        self.write("note.md", "text\n")
        problems = self.found("broken-link", suggest=True)
        self.assertEqual(len(problems), 1)
        self.assertEqual(problems[0].suggestions, ["note.md"])

    def test_headings(self):
        self.write("index.md", "[[n#What's new?]] [a](n.md#whats-new) [b](n.md#same-1)\n"
                               "[[n#^block]] [[#Nope]]\n")
        self.write("n.md", "## What's new?\n## Same\n## Same ##\n")
        problems = self.found("missing-heading")
        self.assertEqual([p.message for p in problems], ['no heading "Nope" in index.md'])
        self.assertEqual(problems[0].line, 2)

    def test_code_is_ignored(self):
        self.write("index.md", "`[[a]]` ``[b](b.md)``\n```\n[[c]]\n# Code\n```\n"
                               "~~~~\n~~~\n[[d]]\n~~~~\n[[e]]\n")
        problems = self.found("broken-link")
        self.assertEqual([(p.line, p.message) for p in problems], [(10, 'cannot find "e"')])

    def test_orphans(self):
        self.write("README.md", "[[linked]]\n")
        self.write("linked.md", "text\n")
        self.write("selfish.md", "[[selfish]]\n")
        self.write(".hidden/skipped.md", "text\n")
        self.assertEqual([p.path for p in self.found("orphan")], ["selfish.md"])

    def test_duplicate_titles(self):
        self.write("a.md", '---\ntitle: "Plan"\n---\n# Something else\n')
        self.write("b.md", "# plan\n")
        self.write("c.md", "# Other\n")
        problems = self.found("duplicate-title")
        self.assertEqual([p.path for p in problems], ["b.md"])
        self.assertIn("a.md", problems[0].message)

    def test_suggestions_only_when_asked(self):
        self.write("index.md", "[[recipies]]\n")
        self.write("Recipes.md", "text\n")
        self.assertEqual(self.found("broken-link")[0].suggestions, [])
        self.assertEqual(self.found("broken-link", True)[0].suggestions, ["Recipes"])


if __name__ == "__main__":
    unittest.main()
