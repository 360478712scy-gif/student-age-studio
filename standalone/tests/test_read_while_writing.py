"""Pages keep opening while the game, another window or an AI tool is writing the same files."""
import json
import threading
import unittest
import urllib.request

from workspace import Workspace, api


class ReadWhileWriting(Workspace):
    tables = {'ItemCfg': {5001: {'id': 5001, 'name': '草莓'}}}

    def setUp(self):
        super().setUp()
        self.server = api.StudioServer(('127.0.0.1', 0), self.store)
        threading.Thread(target=self.server.serve_forever, kwargs={'poll_interval': .01}, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def get(self, path):
        request = urllib.request.Request(self.server.origin + '/api/' + path, headers={'X-Studio-Token': self.server.token})
        with urllib.request.urlopen(request, timeout=20) as response:
            return json.loads(response.read())

    def test_a_table_that_changes_during_the_first_look_is_read_again(self):
        real, left = self.store.table, [2]

        def table(*args, **kwargs):
            if left[0]:
                left[0] -= 1
                raise api.ApiError('读取时配置发生变化，请重新载入。', 409, 'conflict')
            return real(*args, **kwargs)
        self.store.table = table
        self.assertEqual(self.get('bench?projectId=' + self.project.id + '&tables=ItemCfg&refs=&known=')['tables']['ItemCfg']['local']['5001']['name'], '草莓')

    def test_other_errors_are_told_at_once(self):
        calls = []

        def table(*args, **kwargs):
            calls.append(1)
            raise api.ApiError('没有权限。', 403, 'forbidden')
        self.store.table = table
        with self.assertRaises(urllib.error.HTTPError) as refused:
            self.get('bench?projectId=' + self.project.id + '&tables=ItemCfg&refs=&known=')
        self.assertEqual((refused.exception.code, len(calls)), (403, 1))
        refused.exception.close()


if __name__ == '__main__':
    unittest.main()
