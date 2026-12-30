import subprocess
import sys
import unittest
from pathlib import Path


class HelloTest(unittest.TestCase):
    def test_output(self):
        script = Path(__file__).with_name("hello.py")
        result = subprocess.run(
            [sys.executable, str(script)], capture_output=True, text=True, check=True
        )
        self.assertEqual(result.stdout, "Hello from Codex, reviewed by ANNA\n")
        self.assertEqual(result.stderr, "")


if __name__ == "__main__":
    unittest.main()
