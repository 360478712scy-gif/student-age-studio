"""Who plays an event that does not come by itself: another story, an action, small talk, a gift, a goal. Nobody calls those unfinished."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import event_callers
import event_ownership


def event(ident, title, talk=None, **more):
    return {'id': ident, 'title': title, 'type': 0, 'talkId': [talk] if talk else [], 'condition': [], **more}


class Callers(unittest.TestCase):
    def leads(self, events, talks=(), options=(), **tables):
        rows = {'EvtCfg': {str(e['id']): e for e in events}, 'TalkCfg': {str(t['id']): t for t in talks}, 'OptionCfg': {str(o['id']): o for o in options}, **{n: {str(r['id']): r for r in rs} for n, rs in tables.items()}}
        names = {'PersonCfg': {105: '肖清雅'}, 'ItemCfg': {7: '日记本'}, 'ActionCfg': {60: '逛街'}}
        owners = event_ownership.ownership(rows['EvtCfg'], rows['TalkCfg'], rows['OptionCfg'], {})
        return event_callers.leads(rows['EvtCfg'], list(rows), lambda n: rows.get(n, {}), owners, event_ownership._links(rows['TalkCfg'], rows['OptionCfg'], {}),
                                   lambda t, i: next((names.get(n, {}).get(int(i or 0), '') for n in t.split(' / ') if names.get(n, {}).get(int(i or 0))), ''))

    def test_every_way_the_original_uses(self):
        a, b, c, d, e, f, g = (event(901000 + n, f'话题{n}', (901000 + n) * 1000 + 1) for n in range(1, 8))
        first = event(901000, '闲聊开场', 901000001, type=2, condition=[[7, 1, 105, 20]])
        talks = [{'id': 901000001, 'option': [90100001, 90100002, 90100003]}, *({'id': x['talkId'][0]} for x in (a, b, c, d, e, f, g))]
        options = [{'id': 90100001, 'content': '聊电影', 'nextEvtId': a['id']}, {'id': 90100002, 'content': '聊小卖部', 'effect': [[50, 1, b['id']]]}, {'id': 90100003, 'content': '聊爬山', 'talkId': [c['talkId'][0]]}]
        found = self.leads([first, a, b, c, d, e, f, g], talks, options,
                           InteractCfg=[{'id': 1, 'npc': 105, 'text': '正在聊新歌', 'talkId': d['talkId'][0]}], GiftEvtCfg=[{'id': 2, 'npc': [105], 'item': 7, 'talkId': [[e['talkId'][0]]]}],
                           IntentCfg=[{'id': 3, 'name': '听完专辑', 'finishTalk': [f['talkId'][0]]}], ActionEvtCfg=[{'id': 60, 'evts': [g['id']], 'rate': .5}])
        self.assertEqual({k: (v['by'][0]['text'], v['by'][0].get('via'), v['plays']) for k, v in found.items()}, {
            '901001': ('由“闲聊开场”引出', '聊电影', True), '901002': ('由“闲聊开场”引出', '聊小卖部', True), '901003': ('由“闲聊开场”的对话转入', None, True),
            '901004': ('与肖清雅闲聊“正在聊新歌”后', None, True), '901005': ('向肖清雅赠送日记本时', None, True), '901006': ('目标“听完专辑”完成时', None, True), '901007': ('执行“逛街”时随机播放', None, True)})

    def test_what_is_only_put_in_line_is_asked_for_its_conditions_again(self):
        # A round's queue drops an event without conditions; a button does not. Kinds without a queue never come this way.
        give = lambda to: ([{'id': 902000001, 'effect': [[50, 100, to['id']]]}, {'id': to['talkId'][0]}])
        for more, plays in (({}, False), ({'condition': [[3, 1, 902000]]}, True), ({'type': 101}, True), ({'type': 2, 'condition': [[3, 1, 902000]]}, False)):
            to = event(902001, '后来', 902001001, **more)
            with self.subTest(more):
                self.assertEqual(self.leads([event(902000, '先前', 902000001, type=2), to], give(to))['902001']['plays'], plays)

    def test_the_version_for_the_other_sex_opens_with_the_same_event(self):
        both = {**event(903000, '教学', 903000001), 'talkId': [903000001, 903001001], 'condition': [[1, 12, 0, 1]]}
        found = self.leads([both, event(903001, '女生教学', 903001001)], [{'id': 903000001}, {'id': 903001001}])
        self.assertEqual((found['903001']['by'][0]['text'], '903000' in found), ('由“教学”播放', False))

    def test_an_event_that_leads_into_another_is_not_led_itself(self):
        found = self.leads([event(904000, '没人带出', 904000001), event(904001, '正式的', 904001001, condition=[[2, 0, 5]])], [{'id': 904000001, 'nextTalk': [904001001]}, {'id': 904001001}])
        self.assertEqual(sorted(found), ['904001'])

    def test_words_for_the_tools(self):
        self.assertTrue(event_callers.idle(event(1, 'a')) and event_callers.idle({'type': 11}) and not event_callers.idle({'type': 2}) and not event_callers.idle({'type': 0, 'condition': [[999, 1000]]}))


if __name__ == '__main__':
    unittest.main()
