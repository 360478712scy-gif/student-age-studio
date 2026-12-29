"""Picture and sound services the author signed up for, and speech: what is sent, what is kept, that the key stays here, and
that a failure is told in words instead of costing what was made or said."""
from test_assistant_web import PNG, PUBLIC, Internet, picture, told  # first of all: isolates
import array
import base64
import contextlib
import hashlib
import io
import json
import os
import re
import sys
import tarfile
import tempfile
import threading
import time
import unittest
import urllib.parse
import wave
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image

import assistant_media as media
import assistant_voice as voice
import search_text
import studio_mcp
from studio_agent import AgentError

KEY, MP3 = 'sk-test-4f9a27c1', b'ID3\4' + bytes(range(200))
REF, B64 = 'data:image/png;base64,REF', lambda data: base64.b64encode(data).decode()
MORE = {'response_format': 'b64_json', 'output_format': 'png'}
DIALECT = {  # service: (address, what a transparent portrait asks for besides model and prompt, where it goes with a reference picture, what that adds)
    'ark': ('ark.cn-beijing.volces.com/api/v3/images', {**MORE, 'size': '1024x2304', 'watermark': False, 'background': 'transparent'}, 'generations', {'image': [REF]}),
    'bailian': ('dashscope.aliyuncs.com/compatible-mode/v1/images', {'size': '1024x2304', 'response_format': 'b64_json', 'n': 1}, 'generations', {'image': [REF]}),
    'minimax': ('api.minimax.cn/v1/images', {**MORE, 'aspect_ratio': '9:16', 'area': '2K', 'n': 1}, 'edits', {'images': [{'image_url': REF}]}),
    'zhipu': ('open.bigmodel.cn/api/paas/v4/images', {'size': '1024x2048'}, None, None),
    'siliconflow': ('api.siliconflow.cn/v1/images', {'image_size': '720x1280'}, 'generations', {'images': [{'url': REF}]}),
    'openai': ('api.openai.com/v1/images', {'size': '1024x2304', 'output_format': 'png', 'quality': 'high', 'n': 1, 'background': 'transparent'}, 'edits', {'images': [{'image_url': REF}]}),
    'openrouter': ('openrouter.ai/api/v1/images', {'aspect_ratio': '9:16', 'resolution': '2K', 'background': 'transparent'}, 'generations', {'input_references': [{'type': 'image_url', 'image_url': {'url': REF}}]}),
    'custom': ('own.example/v1/images', {'size': '1024x2304', 'n': 1}, 'edits', {'images': [{'image_url': REF}]}),
}


class Service(Internet):
    names = {urllib.parse.urlsplit(s['base']).hostname: PUBLIC for s in [*media.IMAGE.values(), *media.AUDIO.values()] if s['base']} | {'own.example': PUBLIC, 'cdn.example': PUBLIC, 'elsewhere.example': PUBLIC}

    def setUp(self):
        super().setUp()
        self.photo = self.root / 'photo.png'
        self.photo.write_bytes(picture(size=(64, 48)))

    def use(self, what, service, key=KEY, **given):
        given = {'provider': service, 'model': 'm', **({'base': 'https://own.example/v1'} if service == 'custom' else {}), **given}
        self.h.assistant.settings = lambda: {'media': {what: given}}
        self.h.assistant.secrets = SimpleNamespace(get={'media:' + service: key}.get)

    def answer(self, value, status=200):
        self.put('*', value if isinstance(value, (str, bytes)) else json.dumps(value), status)

    def draw(self, service='custom', **given):
        self.use('image', service)
        return told(media.generate_image(self.h, {'prompt': '校服', **given}))

    def play(self, service='elevenlabs', **given):
        self.use('audio', service)
        return media.generate_audio(self.h, {'prompt': '钢琴', **given})

    def sent(self):
        """The last order: (address, body), with pictures written as REF."""
        last = [a for a in self.asked if a.method == 'POST'][-1]
        return last.url, json.loads(re.sub(rb'iVBOR[\w+/=]+', b'REF', last.body))

    def made(self):
        return [f for f in self.files() if f.startswith('work/')]


class Pictures(Service):
    # ── asking ──
    def test_every_service_is_asked_in_its_own_way(self):
        self.answer({'data': [{'b64_json': B64(PNG)}]})
        for service, (url, body, elsewhere, extra) in DIALECT.items():
            for references, last, more in ([], 'generations', {}), ([str(self.photo)], elsewhere, extra):
                if last:
                    with self.subTest(service, references=len(references)):
                        self.draw(service, size='立绘', transparent=True, references=references)
                        where, what = self.sent()
                        prompt = what.pop('prompt')
                        self.assertEqual((where, what), (f'{url}/{last}', {'model': 'm', **body, **more}))
                        self.assertEqual((prompt[:2], '#00B140' in prompt), ('校服', 'background' not in body), 'who cannot leave the background out is asked for a green one')
                        self.assertEqual(self.asked[-1].headers['Authorization'], 'Bearer ' + KEY)

    def test_gemini_and_hunyuan_are_asked_in_their_own_way(self):
        self.answer({'steps': [{'content': [{'type': 'image', 'data': B64(PNG)}]}]})
        self.draw('gemini', size='立绘', transparent=True, references=[str(self.photo)])
        self.assertEqual(self.sent(), ('generativelanguage.googleapis.com/v1beta/interactions', {'model': 'm', 'store': False, 'input': [{'type': 'image', 'mime_type': 'image/png', 'data': 'REF'}, {'type': 'text', 'text': '校服'}],
                                       'response_format': {'type': 'image', 'aspect_ratio': '9:16', 'image_size': '2K', 'mime_type': 'image/png', 'background': 'transparent'}}))
        self.assertEqual((self.asked[-1].headers['x-goog-api-key'], self.asked[-1].headers['Authorization']), (KEY, None))
        self.answer({'choices': [{'delta': {'image': {'url': 'data:image/png;base64,' + B64(PNG)}}}]})
        for references, kind, mode, content in ([], 'text2image', 'transparent_normal', '校服'), ([str(self.photo)], 'image2image', 'transparent_local_edit', [{'type': 'image_url', 'image_url': {'url': REF}}, {'type': 'text', 'text': '校服'}]):
            self.draw('tencent', size='1024x1536', transparent=True, references=references)
            self.assertEqual(self.sent(), ('tokenhub.tencentmaas.com/v1/wand/hunyuan-image/generation', {'model': 'm', 'task_type': kind, 'generation_mode': mode, 'size': '1024x1536', 'messages': [{'role': 'user', 'content': content}]}))

    def test_a_service_that_only_knows_upload_forms_gets_one(self):
        plain, calls = media._call, []

        def call(url, body=None, headers=None, **more):
            calls.append((url, body, headers))
            if isinstance(body, dict):
                refused = AgentError('服务返回：expected multipart/form-data', code='media_failed')
                refused.status = 400
                raise refused
            return json.dumps({'data': [{'b64_json': B64(PNG)}]}).encode(), {}
        with patch.object(media, '_call', call):
            for references, name in ([str(self.photo)], b'name="image"'), ([str(self.photo)] * 2, b'name="image[]"'):
                calls.clear()
                self.draw(references=references)
                (_, first, _), (url, form, headers) = calls
                self.assertIn('images', first)
                self.assertTrue(url.endswith('/images/edits'))
                self.assertTrue(headers['Content-Type'].startswith('multipart/form-data; boundary='))
                self.assertEqual((form.count(name), form.count(b'\x89PNG'), headers['Authorization']), (len(references), len(references), 'Bearer ' + KEY))
                self.assertIn('校服'.encode(), form)
            calls.clear()
            with self.assertRaises(AgentError):
                self.draw('openai', references=[str(self.photo)])
            self.assertEqual(len(calls), 1, 'only addresses of the author’s own are tried twice')
        self.assertIs(media._call, plain)

    def test_a_model_that_edits_a_picture_keeps_its_size(self):
        self.answer({'images': [{'url': 'data:image/png;base64,' + B64(PNG)}]})
        self.use('image', 'siliconflow', model='Qwen/Qwen-Image-Edit-2509')
        media.generate_image(self.h, {'prompt': '校服', 'references': [str(self.photo)]})
        self.assertNotIn('image_size', self.sent()[1])

    def test_the_same_service_abroad_counts_its_reference_pictures(self):
        self.use('image', 'siliconflow', model='Qwen/Qwen-Image-Edit-2509', base='https://api.siliconflow.com/v1')
        calls = []
        with patch.object(media, '_call', lambda url, body=None, headers=None, **more: calls.append((url, body)) or (json.dumps({'images': [{'url': 'data:image/png;base64,' + B64(PNG)}]}).encode(), {})):
            media.generate_image(self.h, {'prompt': '校服', 'references': [str(self.photo), str(self.photo)]})
        url, body = calls[0]
        self.assertTrue(url.startswith('https://api.siliconflow.com/'))
        self.assertNotIn('images', body)
        self.assertTrue(body['image'].startswith('data:image/') and body['image2'].startswith('data:image/'))

    def test_sizes_become_what_the_service_can_draw(self):
        self.answer({'data': [{'b64_json': B64(PNG)}]})
        for service, size, asked in (('openai', '1000X1500', '992x1504'), ('zhipu', 'CG', '2048x1152'), ('zhipu', '头像', '1024x1024'), ('siliconflow', '背景', '1280x720'), ('minimax', '1200x900', '4:3'), ('openrouter', '900x2100', '9:16'), ('ark', '', '1024x1024')):
            with self.subTest(service, size=size):
                self.draw(service, size=size)
                self.assertIn(asked, self.sent()[1].values())

    def test_a_size_written_with_a_times_sign_is_understood(self):
        self.answer({'data': [{'b64_json': B64(PNG)}]})
        self.draw(size='1024×1536')
        self.assertEqual(self.sent()[1]['size'], '1024x1536')

    def test_a_background_from_hunyuan_has_the_shape_of_the_stage(self):
        self.answer({'choices': [{'delta': {'image': {'url': 'data:image/png;base64,' + B64(PNG)}}}]})
        self.draw('tencent', size='背景')
        wide, high = map(int, self.sent()[1]['size'].split('x'))
        self.assertAlmostEqual(wide / high, 16 / 9, delta=.03)

    # ── reference pictures ──
    def test_reference_pictures_are_made_small_and_stay_transparent(self):
        inside = lambda url: Image.open(io.BytesIO(base64.b64decode(url.split(',')[1])))
        Image.new('RGB', (2560, 1920), 'red').save(self.photo)
        large = inside(media._data_url(self.photo))
        self.assertEqual((large.size, large.format), ((2048, 1536), 'JPEG'))
        Image.new('RGBA', (400, 4608), (255, 0, 0, 40)).save(self.photo)
        clear = inside(media._data_url(self.photo))
        self.assertEqual((clear.size, clear.format, clear.getpixel((5, 5))), ((200, 2304), 'PNG', (255, 0, 0, 40)))

    def test_a_photo_from_a_phone_arrives_upright(self):
        note = Image.Exif()
        note[0x0112] = 6
        self.photo.write_bytes(picture('JPEG', (60, 40), exif=note))
        with Image.open(io.BytesIO(base64.b64decode(media._data_url(self.photo).split(',')[1]))) as sent:
            self.assertTrue(sent.size == (40, 60) or sent.getexif().get(0x0112) == 6, sent.size)

    def test_an_order_that_cannot_work_is_not_sent(self):
        for service, given, code in (('custom', {'references': [str(self.root / '没有.png'), str(self.photo)]}, 'error'), ('zhipu', {'references': [str(self.photo)]}, 'no_reference'), ('custom', {'prompt': ' '}, 'error')):
            with self.subTest(service), self.assertRaises(AgentError) as caught:
                self.draw(service, **given)
            self.assertEqual(caught.exception.code, code)
        for service, key in (('openai', ''), ('unheard-of', KEY)):
            self.use('image', service, key)
            with self.assertRaises(AgentError) as caught:
                media.generate_image(self.h, {'prompt': '校服'})
            self.assertEqual(caught.exception.code, 'no_media')
        self.assertEqual(self.asked, [])

    # ── answers ──
    def test_every_form_of_answer_becomes_the_same_file(self):
        link = 'https://cdn.example/out?sign=a%2Fb'
        for tail, raw in (('.png', PNG), ('.jpg', picture('JPEG')), ('.webp', picture('WEBP'))):
            self.put('cdn.example/out', raw)
            for service, said in (('openai', {'data': [{'b64_json': B64(raw)}]}), ('ark', {'data': [{'url': link}]}), ('siliconflow', {'images': [{'url': link}]}), ('custom', {'data': [{'url': 'data:image/png;base64,' + B64(raw)}]}),
                                  ('gemini', {'steps': [{'content': [{'type': 'text', 'text': '好的'}]}, {'content': [{'type': 'image', 'data': B64(raw)}]}]}), ('tencent', {'choices': [{'delta': {'content': '好的'}}, {'delta': {'image': {'url': link}}}]})):
                with self.subTest(service, tail=tail):
                    self.answer(said)
                    file = Path(self.draw(service, name='../' + service)['file'])
                    self.assertEqual((file.parent, file.suffix, file.read_bytes()), (self.root / 'work/generated', tail, raw))
                    self.assertEqual(self.shown[-1], {'k': 'image', 'path': str(file), 'prompt': '校服'})
        self.assertEqual(len(self.made()), 18)

    def test_a_background_that_stayed_although_it_should_not_is_mentioned(self):
        self.answer({'data': [{'b64_json': B64(PNG)}]})
        self.assertEqual([(r['transparent'], 'note' in r) for r in (self.draw(transparent=True), self.draw())], [(False, True), (False, False)])

    def test_a_picture_without_background_is_handed_over(self):
        raw = picture(mode='RGBA', colour=(0, 0, 0, 0))
        self.answer({'data': [{'b64_json': B64(raw)}]})
        got = self.draw(transparent=True)
        self.assertEqual((got['transparent'], 'note' in got, Path(got['file']).read_bytes()), (True, False, raw))

    # ── the key ──
    def test_the_key_goes_to_the_service_alone(self):
        self.put('cdn.example/out', PNG)
        for service in media.IMAGE:
            self.answer({'data': [{'url': 'https://cdn.example/out'}], 'choices': [{'delta': {'image': {'url': 'https://cdn.example/out'}}}], 'steps': [{'content': [{'type': 'image', 'data': B64(PNG)}]}]})
            self.assertNotIn(KEY, str(self.draw(service, references=[str(self.photo)] if service != 'zhipu' else [])))
        for a in self.asked:
            self.assertNotIn(KEY, a.url + a.body.decode())
            self.assertEqual(KEY in str(a.headers), a.method == 'POST', a.url)
        self.assertNotIn(KEY, str(self.shown))
        self.assertFalse([f for f in self.files() if KEY.encode() in (self.root / f).read_bytes()])

    def test_a_service_of_ones_own_needs_no_key(self):
        self.answer({'data': [{'b64_json': B64(PNG)}]})
        self.use('image', 'custom', '')
        media.generate_image(self.h, {'prompt': '校服'})
        self.assertIsNone(self.asked[-1].headers['Authorization'])

    def test_a_service_that_repeats_the_key_does_not_give_it_away(self):
        self.answer({'error': {'message': f"Permission denied: Consumer 'api_key:{KEY}' has been suspended."}}, 403)
        with self.assertRaises(AgentError) as caught:
            self.draw('gemini')
        self.assertNotIn(KEY, str(caught.exception))

    def test_a_service_that_sends_us_elsewhere_does_not_pass_the_key_on(self):
        self.put('own.example/v1/models', status=302, headers={'Location': 'https://elsewhere.example/models'})
        self.put('elsewhere.example/models', '{}')
        self.use('image', 'custom')
        media.check(self.h.assistant, 'image')
        self.assertEqual([a.url for a in self.asked if KEY in str(a.headers)], ['own.example/v1/models'])

    # ── when it goes wrong ──
    def test_what_the_service_complains_about_is_passed_on_in_short(self):
        for status, said in ((400, {'error': {'message': '内容违规'}}), (400, {'error': '内容违规'}), (400, {'message': '内容违规'}), (422, {'detail': {'message': '内容违规'}}), (502, '<h1>内容违规</h1>' + 'x' * 10 ** 6), (200, {'data': [{'error': {'message': '内容违规'}}]})):
            self.answer(said, status)
            with self.subTest(str(said)[:40]), self.assertRaisesRegex(AgentError, '内容违规') as caught:
                self.draw()
            self.assertEqual((caught.exception.code, len(str(caught.exception)) < 500), ('media_failed', True))
        self.assertEqual((self.made(), self.shown), ([], []))

    def test_complaints_in_another_language_are_put_into_chinese_and_reach_the_ai_as_they_are(self):
        for said, shown in (('Invalid API key', '接口密钥无效'), ([{'loc': ['body', 'size'], 'msg': 'Invalid size'}], '错误 422'), ('Unsupported parameter: background', '错误 422'), ('Request was flagged by the safety system', '审核'), ('This model does not support images', '错误 422')):
            self.answer({'detail': said}, 422)
            with self.subTest(said), self.assertRaisesRegex(AgentError, shown) as caught:
                self.draw()
            self.assertNotRegex(str(caught.exception).replace('API', ''), '[A-Za-z]{2}')
            told = studio_mcp.Handler.explain(caught.exception)
            self.assertEqual((told['error'], told['cause']), (str(caught.exception), said if isinstance(said, str) else 'Invalid size'))

    def test_an_answer_of_another_kind_is_an_error_in_words(self):
        for said in ('<!doctype html><title>Sign in</title>', '', '[]', 'null', {'data': ['https://cdn.example/out']}):
            self.answer(said)
            with self.subTest(said), self.assertRaises(AgentError):
                self.draw()

    def test_an_answer_that_breaks_off_is_an_error_in_words(self):
        self.raw('*', b'HTTP/1.0 200 OK\r\nContent-Length: 5000\r\n\r\n{"data"')
        self.assertRaises(AgentError, self.draw)

    def test_pictures_that_cannot_be_opened_are_an_error_in_words(self):
        self.answer({'data': [{'b64_json': B64(picture(size=(90, 90))[:120])}]})
        self.assertRaises(AgentError, self.draw)
        self.answer({'data': [{'b64_json': B64(PNG)}]})
        self.photo.write_text('no picture either')
        self.assertRaises(AgentError, self.draw, references=[str(self.photo)])

    def test_a_slow_service_is_not_asked_and_paid_twice(self):
        came, done, call = threading.Event(), threading.Event(), media._call
        self.addCleanup(done.set)
        self.pages['*'] = lambda visit: (came.set(), done.wait(5))
        with patch.object(media, '_call', lambda *a, **k: call(*a, **{**k, 'timeout': .1})), self.assertRaises(AgentError) as caught:
            self.draw()
        self.assertEqual((came.wait(5), caught.exception.code, len(self.asked)), (True, 'media_timeout', 1))

    def test_no_connection_is_told_apart_from_a_refusal(self):
        self.use('image', 'custom', base='https://nowhere.example/v1')
        with self.assertRaises(AgentError) as caught:
            media.generate_image(self.h, {'prompt': '校服'})
        self.assertEqual(caught.exception.code, 'media_offline')


class Checking(Service):
    def check(self, service='custom', key=KEY, what='image', **given):
        self.use(what, service, key, **given)
        return media.check(self.h.assistant, what)['ok']

    def test_a_working_key_a_wrong_one_and_no_connection(self):
        for what, service, url, header in (('image', 'openai', 'api.openai.com/v1/models', 'Authorization'), ('image', 'gemini', 'generativelanguage.googleapis.com/v1beta/models', 'x-goog-api-key'), ('audio', 'elevenlabs', 'api.elevenlabs.io/v1/models', 'xi-api-key')):
            self.answer({'data': []})
            self.assertTrue(self.check(service, what=what))
            self.assertEqual((self.asked[-1].method, self.asked[-1].url, KEY in self.asked[-1].headers[header]), ('GET', url, True), 'looking costs nothing')
            self.answer({'error': {'message': 'wrong key'}}, 401)
            self.assertFalse(self.check(service, what=what))
        self.answer('', 404)
        self.assertTrue(self.check(), 'a service that has no list of models may still work')
        self.assertFalse(self.check(base='https://nowhere.example/v1'))

    def test_a_wrong_key_at_google_is_noticed(self):
        self.answer({'error': {'code': 400, 'message': 'API key not valid. Please pass a valid API key.', 'status': 'INVALID_ARGUMENT'}}, 400)
        self.assertFalse(self.check('gemini'))

    # Some services answer everything with 200 and say in the text that the key is wrong.
    def test_a_refusal_that_comes_as_a_good_answer_is_noticed(self):
        self.use('image', 'custom')
        look = lambda said: (self.answer(said), media.check(self.h.assistant, 'image'))[1]
        for said, words in (({'success': False, 'message': '无效的令牌'}, '无效的令牌'), ({'code': 401, 'message': 'Invalid token', 'data': None}, '密钥无效或已过期'), ({'code': 'InvalidApiKey', 'msg': 'Invalid API key'}, '密钥无效'), ({'error': {'message': '额度不足'}}, '额度不足'),
                            ({'error': '无效的令牌', 'data': []}, '无效的令牌'), ({'detail': '尚未登录'}, '尚未登录'), ({'base_resp': {'status_code': 1004, 'status_msg': '登录失败'}}, '登录失败'), ({'code': '429', 'message': 'slow down'}, '额度已用完'), ({'success': False, 'data': []}, '')):
            with self.subTest(str(said)):
                got = look(said)
                self.assertEqual((got['ok'], '密钥可用' in got['message']), (False, False))
                self.assertIn(words, got['message']); self.assertNotRegex(got['message'].replace('API', ''), '[A-Za-z]{2}')
        for said in ({'data': [{'id': 'm'}]}, {'object': 'list', 'data': [], 'message': 'ok'}, {'models': [{'name': 'm'}], 'error': None}, [{'model_id': 'm'}], [], {'code': 0, 'message': 'success', 'data': [{'id': 'm'}]}):
            with self.subTest(str(said)):
                self.assertEqual(look(said), {'ok': True, 'message': '密钥可用。'})
        for said in ({'object': 'list'}, {'code': 0, 'message': 'success', 'data': {'list': []}}, {'success': True, 'msg': 'ok'}, {'base_resp': {'status_code': 0, 'status_msg': 'success'}}):
            with self.subTest(str(said)):
                self.assertIn('首次生成时确认', look(said)['message'], 'neither a list nor a complaint')

    def test_an_address_or_a_key_that_cannot_be_used_is_noticed(self):
        for given in ({'base': ''}, {'base': 'own.example/v1'}, {'key': '密钥sk-1'}):
            with self.subTest(given):
                self.assertFalse(self.check(**given))

    def test_a_web_page_is_not_taken_for_a_working_key(self):
        self.answer('<!doctype html><title>Welcome</title>')
        self.assertFalse(self.check(base='https://own.example'))


class Sounds(Service):
    def test_every_service_is_asked_in_its_own_way_and_its_sound_is_kept(self):
        eleven = lambda what, **body: (f'api.elevenlabs.io/v1/{what}?output_format=mp3_44100_192', body)
        ark = lambda kind: ('ark.cn-beijing.volces.com/api/v3/contents/generations', {'model': 'm', 'output_format': kind, 'audio_config': {'sample_rate': 44100}, 'watermark': False})
        self.put('cdn.example/out', MP3)
        for service, kind, tail, (url, body) in (('elevenlabs', 'music', '.mp3', eleven('music', model_id='m', prompt='钢琴', music_length_ms=75000, force_instrumental=True, generation_mode='loop')),
                                                 ('elevenlabs', 'sound', '.mp3', eleven('sound-generation', model_id='eleven_text_to_sound_v3', text='钢琴', duration_seconds=3, loop=False)),
                                                 ('elevenlabs', 'ambient', '.mp3', eleven('sound-generation', model_id='eleven_text_to_sound_v3', text='钢琴', duration_seconds=20, loop=True)),
                                                 ('ark', 'music', '.mp3', ark('mp3')), ('ark', 'sound', '.mp3', ark('wav')), ('gemini', 'music', '.mp3', ('generativelanguage.googleapis.com/v1beta/interactions', {'model': 'm', 'store': False}))):
            with self.subTest(service, kind=kind):
                self.answer(MP3 if service == 'elevenlabs' else {'content': {'audios': [{'url': 'https://cdn.example/out'}]}, 'steps': [{'content': [{'type': 'audio', 'data': B64(MP3)}]}]})
                file = Path(self.play(service, kind=kind)['file'])
                self.assertEqual((file.parent, file.suffix, file.read_bytes()), (self.root / 'work/generated', tail, MP3))
                self.assertEqual((self.shown[-1]['k'], self.shown[-1]['path']), ('audio', str(file)))
                where, what = self.sent()
                words = str(what.pop('content', '')) + str(what.pop('input', ''))
                self.assertEqual((where, what), (url, body))
                self.assertTrue(service == 'elevenlabs' or '钢琴' in words and ('75' if kind == 'music' else '3') in words, words)
        self.assertEqual([KEY in str(a.headers) for a in self.asked], [not a.url.startswith('cdn') for a in self.asked])

    def test_lengths_stay_within_what_the_service_accepts(self):
        self.answer(MP3)
        for kind, seconds, field, asked in (('music', 99999, 'music_length_ms', 600000), ('music', 1, 'music_length_ms', 3000), ('sound', 99, 'duration_seconds', 30), ('sound', .01, 'duration_seconds', .5)):
            self.play(kind=kind, seconds=seconds)
            self.assertEqual(self.sent()[1][field], asked)

    def test_a_music_service_is_not_asked_for_noises(self):
        for service, kind in (('gemini', 'sound'), ('elevenlabs', 'speech')):
            self.assertRaises(AgentError, self.play, service, kind=kind)
        self.assertEqual(self.asked, [])

    def test_something_that_is_no_sound_is_not_kept_as_one(self):
        self.put('cdn.example/out', '<html>This link has expired.</html>')
        for service, said in (('elevenlabs', b''), ('elevenlabs', {'status': 'queued'}), ('ark', {'content': {'audios': [{'url': 'https://cdn.example/out'}]}})):
            self.answer(said)
            with self.subTest(said), self.assertRaises(AgentError):
                self.play(service)
        self.assertEqual(self.made(), [])

    def test_a_service_cannot_point_at_a_file_of_this_computer(self):
        diary = self.root / 'diary.txt'
        diary.write_text('dear diary')
        self.answer({'content': {'audios': [{'url': diary.as_uri()}]}})
        with contextlib.suppress(AgentError):
            self.play('ark')
        self.assertEqual(self.made(), [])

    def test_the_list_of_files_waits_for_what_is_still_arriving(self):
        song, items = self.root / 'song.mp3', [{'k': 'text', 'text': '好的'}, {'k': 'image', 'path': str(self.photo), 'prompt': '校服'}, {'k': 'audio', 'path': str(self.root / 'gone.mp3')}]

        def arrive():
            time.sleep(.05)
            song.write_bytes(MP3)
            items.append({'k': 'audio', 'path': str(song)})
        fetch = threading.Thread(target=arrive)
        self.h.session.driver, self.h.session.data = SimpleNamespace(fetches=[fetch]), {'items': items}
        fetch.start()
        self.assertEqual(media.generated_files(self.h, {})['files'], [{'file': str(song), 'kind': 'audio'}, {'file': str(self.photo), 'kind': 'image', 'about': '校服'}])


# ── speech ──
EAR = '''
import json, struct, sys
say = lambda **row: (sys.stdout.write(json.dumps(row) + '\\n'), sys.stdout.flush())
say(ready=True)
heard = 0
while len(head := sys.stdin.buffer.read(5)) == 5:
    op, length = struct.unpack('<cI', head)
    data = sys.stdin.buffer.read(length)
    if data == b'die': break
    heard = 0 if op == b'S' else heard + length
    say(text='', final=str(heard))
    if data == b'answer and die': break
'''
RECOGNISER = '''
class Stream:
    def __init__(self, words): self.words, self.samples, self.quiet, self.waiting = words, 0, 0, 0
    def accept_waveform(self, rate, samples):
        self.samples, self.waiting = self.samples + len(samples), self.waiting + 1
        self.quiet = 0 if any(samples) else self.quiet + len(samples)
    def input_finished(self): self.words += ' end'
class OnlineRecognizer:
    from_transducer = classmethod(lambda cls, **files: cls())
    create_stream = lambda self, words='': Stream(words)
    is_ready = lambda self, stream: stream.waiting > 0
    def decode_stream(self, stream): stream.waiting -= 1
    get_result = lambda self, stream: f'{stream.samples} {stream.words}'
    is_endpoint = lambda self, stream: stream.quiet >= 14400
'''


def tone(seconds, level=3277):
    """Steady sound: 3277 is a voice at -20 dB, 33 a quiet room at -60 dB."""
    return (array.array('h', [level]) * int(seconds * voice.RATE)).tobytes()


def sentence(level=3277):
    """Half a second of speech and the pause after it, in the packets the window sends."""
    return [tone(.1, 33)] * 3 + [tone(.1, level)] * 5 + [tone(.1, 33)] * 12


class Words(unittest.TestCase):
    SOUNDS = {'肖': ['xiao'], '清': ['qing'], '雅': ['ya'], '小': ['xiao'], '青': ['qing'], '亚': ['ya'], '张': ['zhang'], '章': ['zhang'], '三': ['san'], '山': ['shan'], '宁': ['ning'], '林': ['lin'], '来': ['lai']}

    def setUp(self):
        self.enterContext(patch.object(search_text, 'dictionary', self.SOUNDS))
        voice._sounds.cache_clear()
        self.addCleanup(voice._sounds.cache_clear)

    def test_names_that_sound_the_same_are_written_as_the_mod_writes_them(self):
        for heard, names, written in (('小青亚来了，小青亚！', ['肖清雅'], '肖清雅来了，肖清雅！'), ('章三林', ['张山宁'], '张山宁'), ('肖清雅来了', ['肖清雅'], '肖清雅来了')):
            self.assertEqual(voice.fix_names(heard, names), written)

    def test_nothing_else_is_rewritten(self):
        for heard, names in (('', ['肖清雅']), ('小青亚', []), ('小青', ['肖清雅']), ('小青来了', ['肖清']), ('小青亚和肖清雅', ['肖清雅', '小青亚']), ('Tom 来了……', ['肖清雅', 'Tom', '']), ('小，青，亚', ['肖清雅'])):
            with self.subTest(heard, names=names):
                self.assertEqual(voice.fix_names(heard, names), heard)

    def test_without_the_dictionary_words_stay_as_heard(self):
        with patch.object(search_text, 'dictionary', {}):
            self.assertEqual(voice.fix_names('小青亚来了', ['肖清雅']), '小青亚来了')

    def test_what_the_offline_model_leaves_in_its_words_is_tidied(self):
        for heard, written in (('放学后的剧情， 他忘了带伞', '放学后的剧情，他忘了带伞'), (' 按 OK 键 好 吗', '按OK键好吗'), ('open the door', 'open the door'), ('', ''), (None, ''),
                               ('例会的表情不对', '立绘的表情不对'), ('给她配一张例会', '给她配一张立绘'), ('再开一次例会', '再开一次例会'), ('周例会上说', '周例会上说')):
            self.assertEqual(voice._tidy(heard), written)

    def test_words_of_the_editor_weigh_more_than_names(self):
        self.assertEqual(voice._hotwords(['李明', '立绘'], {'▁' + c for c in '李明立绘的'}).splitlines(), ['▁李 ▁明 :2.0', '▁立 ▁绘 :4.0'])

    def test_hot_words_are_written_in_the_signs_of_the_model(self):
        signs = '肖清雅李明的'
        self.assertEqual(voice._hotwords(['肖清雅', '李明', '王五', 'Tom', '明', '肖清雅', ''], {'▁' + c for c in signs}).splitlines(), ['▁肖 ▁清 ▁雅 :2.0', '▁李 ▁明 :2.0', '▁清 ▁雅 :2.0'])
        self.assertEqual(voice._hotwords(['李明'], set(signs)), '李 明 :2.0')
        self.assertEqual(voice._hotwords(['李明'], set()), '')
        self.assertEqual(len(voice._hotwords([a + b + c + '明' for a in signs for b in signs for c in signs] * 2, set(signs) | {'明'}).splitlines()), 216)
        self.assertEqual(len(voice._hotwords([a + b + c for a in signs for b in signs for c in signs] * 2 + [a + b + c + d for a in signs for b in signs for c in signs for d in signs], set(signs)).splitlines()), 300)


class Pauses(unittest.TestCase):
    def ends(self, *pieces):
        """After how many seconds a sentence is said to be over, for (seconds, level) in turn."""
        level, at, out = voice._Level(), 0, []
        with patch.object(voice, 'RATE', 1600):
            for seconds, loudness in pieces:
                for _ in range(round(seconds * 10)):
                    at += .1
                    if level.ended(tone(.1, loudness)):
                        out.append(round(at, 1))
        return out

    def test_a_sentence_ends_once_after_a_pause(self):
        self.assertEqual(self.ends((.5, 33), (1, 3277), (5, 33)), [2.5])
        self.assertEqual(self.ends((1, 3277), (.5, 33), (1, 3277), (3, 0)), [3.5], 'a short breath is no end')

    def test_silence_noise_and_a_cough_are_no_sentence(self):
        for pieces in ([(60, 0)], [(60, 33)], [(1, 33), (.2, 3277), (30, 33)]):
            self.assertEqual(self.ends(*pieces), [])

    def test_ten_minutes_without_a_pause_are_one_sentence(self):
        self.assertEqual(self.ends((.5, 33), *[(.3, 3277), (.1, 100)] * 1500, (3, 33)), [601.4])

    def test_a_fan_that_starts_does_not_hold_the_sentence_open(self):
        self.assertEqual(len(self.ends((1, 3), (120, 580))), 1)

    def test_packets_of_any_size_are_taken(self):
        level = voice._Level()
        self.assertEqual([level.ended(data) for data in (b'', b'\1', b'\1\2\3', b'\0\x80' * 9)], [False] * 4)


class Recogniser(unittest.TestCase):
    """The process that listens on this computer, played by small scripts."""

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(ignore_cleanup_errors=True)))

    def process(self, code=EAR, command=None):
        (self.root / 'ear.py').write_text(code, encoding='utf-8')
        process = voice.Process([sys.executable, '-B', *(command or [str(self.root / 'ear.py')])])
        self.addCleanup(lambda: (process.timer and process.timer.cancel(), process.close()))
        return process

    def test_the_offline_model_gets_the_sound_and_the_names_and_starts_anew_after_a_pause(self):
        (self.root / 'sherpa_onnx.py').write_text(RECOGNISER, encoding='utf-8')
        (self.root / 'tokens.txt').write_text('▁的 1\n▁李 2\n▁明 3\n', encoding='utf-8')
        ear = self.process(command=[voice.__file__, '--voice-worker', str(self.root), str(self.root)])
        ear.warm()
        first = ear.process
        self.assertRaises(voice.VoiceError, ear.call, b'A', tone(.1))
        self.assertEqual(ear.call(b'S', json.dumps({'names': ['李明', '无人'], 'handsFree': True}).encode()), {'ok': True})
        self.assertEqual(ear.call(b'A', tone(.1) + b'\1'), {'text': '1600 ▁李 ▁明 :2.0', 'final': ''})
        self.assertEqual(ear.call(b'A', tone(.9, 0)), {'text': '', 'final': '16000 ▁李 ▁明 :2.0'})
        self.assertEqual(ear.call(b'A', b''), {'text': '0 ▁李 ▁明 :2.0', 'final': ''})
        self.assertEqual(ear.call(b'E'), {'text': '', 'final': '24000 ▁李 ▁明 :2.0 end'})
        self.assertRaises(voice.VoiceError, ear.call, b'E')
        self.assertEqual((ear.call(b'S', b'{}'), ear.process is first), ({'ok': True}, True), 'a step out of order does not end it')

    def test_a_recogniser_that_dies_is_an_error_in_words_and_the_next_start_works(self):
        ear = self.process()
        self.assertRaises(voice.VoiceError, ear.call, b'A', b'1234')
        ear.call(b'S')
        first = ear.process
        self.assertRaises(voice.VoiceError, ear.call, b'A', b'die')
        self.assertRaises(voice.VoiceError, ear.call, b'E')
        self.assertIsNotNone(first.poll())
        ear.call(b'S')
        self.assertEqual((ear.call(b'A', bytes(3 << 20))['final'], ear.process is first), (str(3 << 20), False))

    def test_a_recogniser_that_dies_between_two_packets_is_the_same_error(self):
        ear = self.process()
        ear.call(b'S')
        ear.call(b'A', b'answer and die')
        ear.process.wait(10)
        for _ in range(2):
            self.assertRaises(voice.VoiceError, ear.call, b'A', b'1234')

    def test_a_recogniser_that_cannot_start_leaves_nothing_running(self):
        for code in ('pass', 'print("no model here")', 'print("{}", flush=True)\nimport time\ntime.sleep(60)'):
            ear = self.process(code)
            with self.subTest(code):
                self.assertRaises(voice.VoiceError, ear.call, b'S')
                self.assertIsNone(ear.process)


class Ear:
    """A recogniser inside the test: understands `says`, and fails at the steps in `fails`."""
    command = []

    def __init__(self, says='早上好', fails=b''):
        self.says, self.fails = says, fails

    def call(self, op, payload=b''):
        if op in self.fails:
            raise voice.VoiceError('中断')
        return {b'S': {'ok': True}, b'A': {'text': self.says, 'final': ''}, b'E': {'text': '', 'final': self.says}}[op]

    def close(self):
        pass


class Tool:
    """An AI tool with ears of its own; `answer` is what it makes of a recording."""
    answer = None

    def __init__(self, link, folder):
        pass

    def hear(self, clip, words):
        with wave.open(str(clip)) as file:
            return self.answer(file.readframes(10 ** 9))

    def close(self):
        pass


def gone(sound):
    raise ConnectionError('gone')


class Talking(Service):
    """One author, one microphone."""
    TOOL = {'id': 'tool', 'name': '某工具', 'kind': 'api', 'models': [{'id': 'hears', 'audio': True, 'default': True}]}

    def listen(self, ear, link=TOOL, **settings):
        assistant = SimpleNamespace(connections=lambda: [link] if link else [], settings=lambda: {'voice': settings}, root=self.root, server=None, _keyed=lambda link: {**link, 'key': KEY}, publish=lambda event: None)
        self.enterContext(patch.object(voice.Voice, '_near', lambda self: ear))
        return voice.Voice(assistant)

    def tool(self, answer):
        self.enterContext(patch.object(Tool, 'answer', staticmethod(answer)))
        self.enterContext(patch.object(voice, 'ears_of', lambda link, model=None: Tool))

    def say(self, v, *sounds, **given):
        v.start({'link': 'tool', **given})
        return [v.audio(sound) for sound in sounds]

    def heard(self, clip):
        with wave.open(str(self.root / 'inbox' / clip['id'])) as file:
            self.assertEqual((file.getframerate(), file.getnchannels(), file.getsampwidth()), (16000, 1, 2))
            return file.readframes(10 ** 9)

    def test_a_tool_that_can_hear_gets_the_recording_beside_the_words(self):
        v = self.listen(Ear())
        self.say(v, tone(.5, 33), tone(1))
        end = v.stop()
        self.assertEqual((end['final'], self.heard(end['clip'])), ('早上好', tone(.5, 33) + tone(1)))
        self.assertEqual(v.stop(), {'final': ''}, 'nothing is sent twice')

    def test_recordings_stay_here_when_the_author_wants_that(self):
        v = self.listen(Ear(), source='local')
        self.say(v, tone(.5, 33), tone(1))
        self.assertEqual(v.stop(), {'final': '早上好', 'draft': '早上好'})
        self.assertFalse([f for f in self.files() if 'inbox' in f or 'wav' in f])

    def test_words_heard_in_silence_are_not_sent(self):
        for free in (False, True):
            v = self.listen(Ear('嗯'))
            self.assertEqual([r['draft'] for r in self.say(v, *[tone(.1, 0)] * 9, handsFree=free)], [''] * 9)
            self.assertEqual(v.stop()['final'], '')
        self.assertEqual([f for f in self.files() if 'inbox' in f], [])

    def test_quiet_words_count_however_they_are_packed(self):
        words = [tone(.1, 15)] * 5 + ([tone(.1, 260)] * 3 + [tone(.1, 30)]) * 6
        for sounds in (words, [b''.join(words)]):
            v = self.listen(Ear())
            self.say(v, *sounds)
            with self.subTest(packets=len(sounds)):
                self.assertEqual(v.stop()['final'], '早上好')

    def test_ten_minutes_in_one_breath_do_not_fill_the_memory(self):
        with patch.object(voice, 'RATE', 160):
            v, minute = self.listen(Ear()), 60 * 160 * 2
            self.say(v, *[tone(5, 1000 + n) for n in range(12 * 25)])
            self.assertLessEqual(len(v.turn['pcm']), 10 * minute)
            self.assertGreaterEqual(len(v.turn['pcm']), 8 * minute)
            self.assertEqual(v.turn['pcm'][-minute:], b''.join(tone(5, 1000 + n) for n in range(12 * 24, 12 * 25)), 'the end is what counts')

    def clips(self, *packets):
        return [self.heard(r['clip']) for r in self.say(self.listen(None), *packets, handsFree=True) if r.get('clip')]

    def test_without_ears_here_a_pause_sends_the_sentence_to_the_tool(self):
        self.assertEqual([(clip.count(tone(.1)), clip.count(tone(.1, 2000))) for clip in self.clips(*sentence(), *sentence(2000))], [(5, 0), (0, 5)])

    def test_the_silence_before_a_sentence_is_not_sent_along(self):
        self.assertLess([len(clip) for clip in self.clips(*[tone(.1, 33)] * 300, *sentence())], [len(tone(6))])

    def test_the_silence_between_two_sentences_is_not_sent_along(self):
        self.assertLess(max(len(clip) for clip in self.clips(*sentence(), *[tone(.1, 33)] * 300, *sentence())), len(tone(6)))

    def test_a_recogniser_that_fails_at_the_start_leaves_it_to_the_tool(self):
        v = self.listen(Ear(fails=b'S'))
        self.say(v, tone(.5, 33), tone(1))
        self.assertEqual(len(self.heard(v.stop()['clip'])), len(tone(1.5)))
        v = self.listen(Ear(fails=b'S'), None)
        self.assertRaises(voice.VoiceError, v.start, {})
        self.assertIsNone(v.turn)

    def test_a_recogniser_that_fails_at_the_end_does_not_lose_the_recording(self):
        v = self.listen(Ear(fails=b'E'))
        self.say(v, tone(.5, 33), tone(1))
        self.assertEqual(self.heard(v.stop()['clip']), tone(.5, 33) + tone(1))

    def test_a_tool_that_does_not_answer_leaves_the_words_understood_here(self):
        for near, answer, final in (Ear(), gone, '早上好'), (Ear(), lambda sound: '', '早上好'), (Ear(), lambda sound: '早上坏', '早上坏'), (None, lambda sound: '早上坏', '早上坏'):
            self.tool(answer)
            v = self.listen(near)
            self.say(v, tone(.5, 33), tone(1))
            self.assertEqual(v.stop()['final'], final)
        self.tool(gone)
        v = self.listen(None)
        self.say(v, tone(.5, 33), tone(1))
        self.assertRaisesRegex(voice.VoiceError, '^语音识别失败：连接中断。$', v.stop)
        self.assertFalse([f for f in self.files() if f.endswith('.wav')])

    def test_a_sentence_nobody_understood_is_mentioned_hands_free_as_well(self):
        self.tool(gone)
        v = self.listen(None)
        try:
            heard = [*self.say(v, *sentence(), handsFree=True), v.stop()]
        except voice.VoiceError as error:
            heard = error
        self.assertRegex(str(heard), '语音识别失败')

    def test_sentences_arrive_in_the_order_they_were_said(self):
        later = threading.Event()

        def answer(sound):
            if tone(.1) in sound:
                later.wait(.3)
                time.sleep(.2)
                return '第一句'
            later.set()
            return '第二句'
        self.tool(answer)
        v = self.listen(None)
        rows = self.say(v, *sentence(), *sentence(2000), handsFree=True)
        self.assertEqual([r['final'] for r in [*rows, *v.stop().get('earlier', [])] if 'final' in r], ['第一句', '第二句'])

    def test_no_tool_stays_open_after_two_quick_starts(self):
        both, opened, closed = threading.Barrier(2), [], []

        class Slow(Tool):
            def __init__(self, link, folder):
                opened.append(self)
                with contextlib.suppress(threading.BrokenBarrierError):
                    both.wait(.5)

            def close(self):
                closed.append(self)
        v, before = self.listen(None), set(threading.enumerate())
        with patch.object(voice, 'ears_of', lambda link, model=None: Slow):
            v.start({'link': 'tool'})
            v.start({'link': 'tool', 'handsFree': True})
        for thread in set(threading.enumerate()) - before:
            thread.join(5)
        v.close()
        self.assertEqual(set(closed), set(opened))

    def test_recordings_that_were_never_sent_go_after_a_day_and_nothing_else_does(self):
        inbox = self.root / 'inbox'
        inbox.mkdir()
        for name, age in ((voice.SPOKEN + 'f' * 27, 90000), (voice.SPOKEN + 'e' * 27, 60), ('b' * 32, 90000)):
            (inbox / name).write_bytes(b'x')
            os.utime(inbox / name, (time.time() - age,) * 2)
        v = self.listen(Ear())
        self.say(v, tone(.5, 33), tone(1))
        self.assertEqual({v.stop()['clip']['id'], voice.SPOKEN + 'e' * 27, 'b' * 32}, {p.name for p in inbox.iterdir()})

    def test_deepseek_hears_with_its_key_at_its_own_address_only(self):
        kind = lambda url: voice.ears_of({'id': 'own-1', 'kind': 'api', 'url': url, 'models': []})
        self.assertIs(kind('https://api.deepseek.com/v1'), voice.DeepSeekEars)
        for url in ('https://api.deepseek.com.evil.example/v1', 'https://evil.example/api.deepseek.com', '', None):
            self.assertIsNone(kind(url))
        clip = self.root / 'clip.wav'
        clip.write_bytes(b'RIFF' + bytes(range(256)))
        with patch.dict(self.names, {'api.deepseek.com': PUBLIC}):
            self.answer({'text': ' 早上好 '})
            self.assertEqual(voice.DeepSeekEars({'key': KEY}, self.root).hear(clip, []), '早上好')
        asked = self.asked[-1]
        self.assertEqual((asked.url, asked.headers['Authorization'], asked.body.count(clip.read_bytes())), ('api.deepseek.com/v1/tools/asr', 'Bearer ' + KEY, 1))
        self.assertIn(asked.headers.get_param('boundary').encode(), asked.body.splitlines()[-1])


class Packages(Internet):
    """The offline model, fetched once from one of several mirrors."""
    names = {'one.example': PUBLIC, 'two.example': PUBLIC}
    DATA = bytes(range(256)) * 2000

    def mirror(self, url, data=DATA, stops=None, resumes=True):
        def page(visit):
            start = int((visit.headers.get('Range') or 'bytes=0-')[6:-1]) if resumes else 0
            visit.send_response(206 if start else 200)
            visit.send_header('Content-Length', str(len(data) - start))
            visit.end_headers()
            visit.wfile.write(data[start:stops])
        self.pages[url] = page

    def fetch(self, digest=hashlib.sha256(DATA).hexdigest()):
        self.reported = []
        return voice._fetch(['http://one.example/f', 'http://two.example/f'], len(self.DATA), digest, self.root / 'model/f', self.reported.append)

    def test_a_download_that_breaks_off_goes_on_at_the_next_mirror(self):
        for resumes in (True, False):
            self.asked.clear()
            self.mirror('one.example/f', stops=300000)
            self.mirror('two.example/f', resumes=resumes)
            self.assertEqual(self.fetch().read_bytes(), self.DATA)
            self.assertEqual([a.headers.get('Range') for a in self.asked], [None, 'bytes=300000-'])
            self.assertEqual((self.reported[-1], self.files()), (len(self.DATA), ['model/f']))

    def test_a_download_that_was_given_up_goes_on_where_it_stopped(self):
        self.mirror('one.example/f', stops=300000)
        self.assertRaises(voice.VoiceError, self.fetch)
        self.assertEqual(self.files(), ['model/f.part'], 'half a model does not get its name')
        self.asked.clear()
        self.mirror('one.example/f')
        self.assertEqual(self.fetch().read_bytes(), self.DATA)
        self.assertEqual([a.headers.get('Range') for a in self.asked], ['bytes=300000-'])

    def test_wrong_bytes_are_never_kept(self):
        self.mirror('one.example/f', b'x' * len(self.DATA))
        self.mirror('two.example/f')
        self.assertEqual(self.fetch().read_bytes(), self.DATA)
        (self.root / 'model/f').unlink()
        for wrong in (b'x' * len(self.DATA), self.DATA + b'more'):
            self.mirror('two.example/f', wrong)
            self.assertRaises(voice.VoiceError, self.fetch)
            self.assertEqual(self.files(), [])

    def test_a_mirror_that_talks_nonsense_is_left_for_the_next(self):
        self.mirror('two.example/f')
        for answer in (b'\0\1 nonsense\r\n\r\n', b'HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n400\r\nabc'):
            self.raw('one.example/f', answer)
            with self.subTest(answer[:12]):
                self.assertEqual(self.fetch().read_bytes(), self.DATA)

    def test_an_installation_that_failed_says_why_and_can_be_repeated(self):
        done = threading.Event()
        v = voice.Voice(SimpleNamespace(publish=lambda event: done.set()))
        with patch.object(v, 'system', lambda: None), patch.object(voice.Model, 'install', side_effect=[OSError('disk full'), None]):
            for problem in ('磁盘空间不足。', None):
                done.clear()
                v.install()
                self.assertTrue(done.wait(5))
                self.assertEqual(v.loading and v.loading['error'], problem)

    def test_only_what_is_needed_is_unpacked_and_only_into_its_folder(self):
        wheel, archive, mark = io.BytesIO(), io.BytesIO(), lambda data: (len(data), hashlib.sha256(data).hexdigest())
        with zipfile.ZipFile(wheel, 'w') as z:
            for name in ('sherpa_onnx/__init__.py', 'sherpa_onnx/include/a.h', 'sherpa_onnx/../../evil.py', '../evil.py', 'setup.py'):
                z.writestr(name, name)
        with tarfile.open(fileobj=archive, mode='w:bz2') as t:
            for name in (*(f'model/{m}' for m in voice.MEMBERS), 'model/README.md', '../evil.txt', '../../tokens.txt/evil'):
                entry = tarfile.TarInfo(name)
                entry.size = len(name)
                t.addfile(entry, io.BytesIO(name.encode()))
        self.mirror('one.example/a/w.whl', wheel.getvalue())
        self.mirror('one.example/m.tar.bz2', archive.getvalue())
        model, reported = voice.Model(self.root / 'Voice'), []
        with patch.object(voice, '_key', lambda: 'here'), patch.dict(voice.WHEELS, {'here': [('a/w.whl', *mark(wheel.getvalue()))]}), patch.object(voice, 'PYPI', ['http://one.example/']), patch.object(voice, 'MODEL', (['http://one.example/m.tar.bz2'], *mark(archive.getvalue()))):
            self.assertIsNone(model.paths())
            model.install(reported.append)
        runtime, weights = model.paths()
        self.assertEqual({(self.root / f).relative_to(runtime if (self.root / f).is_relative_to(runtime) else weights).as_posix() for f in self.files()}, {'ok', 'sherpa_onnx/__init__.py', *voice.MEMBERS})
        self.assertEqual((reported[-1], (weights / 'tokens.txt').read_text()), (1, 'model/tokens.txt'))
        self.assertTrue(all(part < 1 for part in reported[:-1]) and reported == sorted(reported), 'unpacking takes a while as well: the window may not say it is done before')


if __name__ == '__main__':
    unittest.main()
