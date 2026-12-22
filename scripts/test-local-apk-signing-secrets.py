#!/usr/bin/env python3
"""Testy lokálního podpisu APK s náhradami keytool a gh, bez GitHubu."""
import os
from pathlib import Path
import stat
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).with_name("local-apk-signing-secrets.py")


class LocalApkSigningTest(unittest.TestCase):
    def test_generate_reuse_and_upload_without_printing_secrets(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            home = root / "home"
            home.mkdir()
            mock_bin = root / "bin"
            mock_bin.mkdir()
            keytool = mock_bin / "keytool"
            keytool.write_text(
                """#!/bin/sh
printf '%s\\n' "$*" >> "$MOCK_KEYTOOL_ARGS"
keystore=""
prev=""
for arg in "$@"; do
  if [ "$prev" = "-keystore" ]; then keystore=$arg; fi
  prev=$arg
done
printf 'generated-keystore' > "$keystore"
chmod 600 "$keystore"
exit 0
"""
            )
            keytool.chmod(0o700)
            gh = mock_bin / "gh"
            gh.write_text(
                """#!/bin/sh
printf '%s\\n' "$*" >> "$MOCK_ARGS"
if [ "$1" = secret ] && [ "$2" = set ]; then
  cat > "$MOCK_DIR/$3"
  exit 0
fi
if [ "$1" = repo ]; then
  printf 'l-ra/wallet-sandbox\\n'
  exit 0
fi
exit 1
"""
            )
            gh.chmod(0o700)
            env = dict(
                os.environ,
                HOME=str(home),
                PATH=f"{mock_bin}:" + os.environ["PATH"],
                MOCK_ARGS=str(root / "args"),
                MOCK_DIR=str(root / "secrets"),
                MOCK_KEYTOOL_ARGS=str(root / "keytool-args"),
            )
            (root / "secrets").mkdir()

            dry = subprocess.run(
                ["python3", str(SCRIPT), "--dry-run", "--repo", "l-ra/wallet-sandbox"],
                env=env,
                text=True,
                capture_output=True,
            )
            self.assertEqual(dry.returncode, 0, dry.stderr)
            store = home / ".config" / "wallet-sandbox" / "apk-signing"
            self.assertFalse(store.exists())
            self.assertIn("ANDROID_KEYSTORE_BASE64", dry.stdout)
            self.assertIn("Úložiště zatím není", dry.stdout)
            self.assertFalse((root / "args").exists())
            self.assertFalse((root / "keytool-args").exists())

            first = subprocess.run(
                ["python3", str(SCRIPT), "--repo", "l-ra/wallet-sandbox"],
                env=env,
                text=True,
                capture_output=True,
            )
            self.assertEqual(first.returncode, 0, first.stderr)
            self.assertTrue((store / "sign").is_file())
            self.assertEqual(stat.S_IMODE(store.stat().st_mode), 0o700)
            self.assertEqual(stat.S_IMODE((store / "sign").stat().st_mode), 0o600)
            self.assertEqual(stat.S_IMODE((store / "signing.env").stat().st_mode), 0o600)
            meta = (store / "signing.env").read_text()
            password = [
                line.split("=", 1)[1]
                for line in meta.splitlines()
                if line.startswith("ANDROID_KEY_PASSWORD=")
            ][0]
            combined = first.stdout + first.stderr
            self.assertNotIn(password, combined)
            self.assertNotIn("generated-keystore", combined)
            keytool_args = (root / "keytool-args").read_text()
            self.assertNotIn(password, keytool_args)
            self.assertIn("-storepass:env", keytool_args)
            args = (root / "args").read_text()
            self.assertIn("secret set ANDROID_KEYSTORE_BASE64 --repo l-ra/wallet-sandbox", args)
            self.assertIn("secret set ANDROID_KEY_ALIAS --repo l-ra/wallet-sandbox", args)
            self.assertIn("secret set ANDROID_KEY_PASSWORD --repo l-ra/wallet-sandbox", args)
            self.assertNotIn(password, args)
            self.assertEqual((store / "signing.env").read_text(), meta)

            second = subprocess.run(
                ["python3", str(SCRIPT), "--repo", "l-ra/wallet-sandbox"],
                env=env,
                text=True,
                capture_output=True,
            )
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertEqual((store / "signing.env").read_text(), meta)
            self.assertNotIn(password, second.stdout + second.stderr)
            self.assertEqual((root / "keytool-args").read_text().count("-genkeypair"), 1)


if __name__ == "__main__":
    unittest.main()
