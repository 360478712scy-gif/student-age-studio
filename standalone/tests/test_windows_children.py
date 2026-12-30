"""What the Windows window starts and what it waits for, as far as this can be said without Windows."""
import sys
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'desktop/windows'))
import child_processes


class Children(unittest.TestCase):
    def test_a_browser_is_started_beside_the_app(self):
        with patch.object(child_processes.subprocess, 'Popen') as start:
            self.assertTrue(child_processes.Outside().open('https://example.com/?a=1&b=2'))
            self.assertFalse(child_processes.Outside().open('file:///C:/x.exe'))
        self.assertEqual(start.call_count, 1)
        self.assertEqual((start.call_args.args[0][1:], start.call_args.kwargs['creationflags']), (['url.dll,FileProtocolHandler', 'https://example.com/?a=1&b=2'], 0x01000000))
        with patch.object(child_processes.subprocess, 'Popen', side_effect=OSError):
            self.assertFalse(child_processes.Outside().open('https://example.com'), 'the usual way is tried next')

    def test_a_page_that_is_gone_is_not_waited_for(self):
        def broken(_): raise RuntimeError
        self.assertTrue(child_processes.responds(SimpleNamespace(evaluate_js=lambda _: 1), 1))
        self.assertFalse(child_processes.responds(SimpleNamespace(evaluate_js=lambda _: threading.Event().wait(5)), .05))
        self.assertFalse(child_processes.responds(SimpleNamespace(evaluate_js=broken), .05))


if __name__ == '__main__':
    unittest.main()
