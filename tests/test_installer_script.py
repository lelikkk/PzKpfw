"""Static checks of installer/PzKpfw.iss (Inno Setup cannot be compiled on the test machines)."""
import re
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "installer" / "PzKpfw.iss"


class InstallerScriptTests(unittest.TestCase):
    def setUp(self):
        self.text = SCRIPT.read_text(encoding="utf-8-sig")
        section = self.text.split("[CustomMessages]", 1)[1].split("\n[", 1)[0]
        self.messages = dict(re.findall(r"^([\w.]+)=(.*)$", section, re.M))

    def test_every_custom_message_exists_in_every_language_with_the_same_arguments(self):
        used = set(re.findall(r"CustomMessage\('(\w+)'\)", self.text)) | set(re.findall(r"\{cm:(\w+)", self.text))
        own = {name for name in self.messages if "." not in name}
        for name in sorted(used & own | own):
            for prefix in ("", "russian.", "ukrainian."):
                self.assertIn(prefix + name, self.messages, prefix + name)
                self.assertEqual(sorted(set(re.findall(r"%\d", self.messages[prefix + name]))),
                                 sorted(set(re.findall(r"%\d", self.messages[name]))), prefix + name)

    def test_existing_installation_is_reported_only_in_interactive_runs(self):
        body = self.text.split("function InitializeSetup: Boolean;", 1)[1].split("\nend;", 1)[0]
        self.assertLess(body.index("WizardSilent"), body.index("MsgBox"))     # updates from the program are silent
        for name in ("SameInstalled", "OlderInstalled", "NewerInstalled"):
            self.assertIn(f"CustomMessage('{name}')", body)
        self.assertIn("'{' + '{#AppGuid}' + '}_is1'", self.text)              # the uninstall key of this AppId
        self.assertIn('#define AppId "{{" + AppGuid + "}"', self.text)


if __name__ == "__main__":
    unittest.main()
