"""The site must not use anything that Hugo has deprecated.

The theme is a submodule that is not edited here, so a theme template with a
deprecated name is replaced by a copy under layouts/. The copy may differ from
the theme file only in its header comment and in the renamed expression.
"""
import glob
import os
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
THEME = os.path.join(ROOT, "themes", "hugo-theme-stack-podcast")
HAS_THEME = os.path.isdir(os.path.join(THEME, "layouts"))

DEPRECATED = re.compile(r"\.Site\.LanguageCode\b|\bsite\.LanguageCode\b|"
                        r"\.Site\.Data\b|\bsite\.Data\b|\.IsNode\b")

# Each override and the renames that separate it from the theme file.
OVERRIDES = {
    "layouts/_default/baseof.html": [(".Site.LanguageCode", ".Site.Language.Locale")],
    "layouts/partials/helper/external.html": [(".Context.Site.Data", "hugo.Data")],
}

HEADER = re.compile(r"\A\{\{- /\*.*?\*/ -\}\}\n", re.DOTALL)


def read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as f:
        return f.read()


class Sources(unittest.TestCase):
    def test_config_uses_locale(self):
        config = read(ROOT, "config.toml")
        self.assertIsNone(re.search(r"(?m)^\s*languageCode\s*=", config))
        self.assertRegex(config, r'(?m)^locale = "it-it"$')

    def test_own_templates_use_no_deprecated_names(self):
        for path in glob.glob(os.path.join(ROOT, "layouts", "**", "*.*"), recursive=True):
            name = os.path.relpath(path, ROOT)
            with self.subTest(template=name):
                # The header of an override names what it replaces.
                self.assertEqual(DEPRECATED.findall(HEADER.sub("", read(path))), [])


@unittest.skipUnless(HAS_THEME, "the theme submodule is not checked out")
class ThemeOverrides(unittest.TestCase):
    def test_every_deprecated_theme_template_is_overridden(self):
        layouts = os.path.join(THEME, "layouts")
        for path in glob.glob(os.path.join(layouts, "**", "*.*"), recursive=True):
            name = os.path.relpath(path, THEME)
            if DEPRECATED.search(read(path)):
                with self.subTest(template=name):
                    self.assertTrue(os.path.isfile(os.path.join(ROOT, name)))

    def test_overrides_differ_from_the_theme_only_in_the_renames(self):
        for name, renames in OVERRIDES.items():
            with self.subTest(template=name):
                override = read(ROOT, name)
                header = HEADER.match(override)
                self.assertIsNotNone(header, "no comment at the top of the file")
                self.assertIn("themes/hugo-theme-stack-podcast/" + name, header.group(0))
                expected = read(THEME, name)
                for old, new in renames:
                    self.assertIn(old, expected)
                    expected = expected.replace(old, new)
                self.assertEqual(override[header.end():], expected)


class Build(unittest.TestCase):
    def test_build_reports_no_deprecations(self):
        if not shutil.which("hugo"):
            self.skipTest("hugo is not installed")
        if not HAS_THEME:
            self.skipTest("the theme submodule is not checked out")
        with tempfile.TemporaryDirectory() as tmp:
            # Info level: Hugo reports a deprecation there before it becomes a warning.
            run = subprocess.run(
                ["hugo", "--source", ROOT, "--destination", os.path.join(tmp, "site"),
                 "--cacheDir", os.path.join(tmp, "cache"), "--logLevel", "info"],
                capture_output=True, text=True)
        log = run.stdout + run.stderr
        self.assertEqual(run.returncode, 0, log[-2000:])
        self.assertEqual(sorted({l for l in log.splitlines() if "deprecated:" in l}), [])


if __name__ == "__main__":
    unittest.main()
