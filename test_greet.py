import unittest

from greet import greet


class GreetTest(unittest.TestCase):
    def test_name(self):
        self.assertEqual(greet("ANNA"), "Hello, ANNA!")

    def test_empty_name(self):
        self.assertEqual(greet(""), "Hello, world!")


if __name__ == "__main__":
    unittest.main()
