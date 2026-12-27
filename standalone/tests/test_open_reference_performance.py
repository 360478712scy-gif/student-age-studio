"""Warm opens and reference menus must not bypass segmented reads."""
import copy
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import server as b
import playback_repair

class WarmReferences(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup);root=Path(temp.name)
        env=patch.dict(os.environ,{'STUDIO_USER_DATA_ROOT':str(root/'User'),'STUDIO_CACHE_ROOT':str(root/'Cache')});env.start();self.addCleanup(env.stop)
        self.store=b.StudioStore(root/'Mods',root/'Workshop',root/'Game',asset_settings_path=root/'assets.json')
        self.id=self.store.create('Warm references')['id'];self.project=self.store.project(self.id)
        self.cfg=self.project.path/'Cfgs/zh-cn'
        self.write('TalkCfg',{'1':{'id':1,'content':'before','nextTalk':[],'check':[[1,3]]}})
        self.write('EvtCfg',{'1':{'id':1,'title':'event','talkId':[1],'condition':[[1,1]]}})
    def write(self,name,rows):
        (self.cfg/(name+'.json')).write_bytes(b.json_bytes(rows))
    def test_warm_open_runs_real_repair_without_full_load(self):
        import threading,urllib.request,urllib.parse
        host=b.StudioServer(('127.0.0.1',0),self.store)
        thread=threading.Thread(target=host.serve_forever,daemon=True);thread.start()
        try:
            request=urllib.request.Request(host.origin+'/api/project?'+urllib.parse.urlencode({'id':self.id,'talkStorage':'segmented'}),headers={'X-Studio-Token':host.token})
            with urllib.request.urlopen(request) as response:first=json.load(response)
            with patch.object(self.store,'load',side_effect=AssertionError('warm full load')):
                with urllib.request.urlopen(request) as response:second=json.load(response)
            self.assertEqual(first['segmentedTalks']['generation'],second['segmentedTalks']['generation'])
            self.assertEqual(first.get('warnings'),second.get('warnings'))
        finally:
            host.shutdown();host.server_close();host.media_warmup.close();thread.join(5)
    def test_managed_music_repair_invalidates_on_external_edit(self):
        path=self.project.path/'StudentAgeStudio/audio-cues.json';path.parent.mkdir(exist_ok=True)
        path.write_bytes(b.json_bytes({'bgm':[{'audioId':3,'talkIds':[1]}],'sfx':{}}))
        doc={'talks':{'1':{'id':1}},'localIds':{'talks':['1']},'audioCues':{'bgm':[{'audioId':3,'talkIds':[1]}],'sfx':{}},'events':{},'options':{}}
        def load(_):return {**copy.deepcopy(doc),'revision':self.store.revision(self.project)}
        with patch.object(self.store,'load',side_effect=load) as loads,patch.object(self.store,'table',return_value={'rows':{}}),patch('native_audio.export') as export:
            self.assertFalse(playback_repair.repair(self.store,self.id));self.assertFalse(playback_repair.repair(self.store,self.id));self.assertEqual(loads.call_count,1)
            self.write('EvtCfg',{'1':{'id':1,'title':'changed','talkId':[1]}})
            playback_repair.repair(self.store,self.id);self.assertEqual(loads.call_count,2)
            def repair(cues,previous,talks,*args):talks['1']['audio']=3
            self.write('EvtCfg',{'1':{'id':1,'title':'changed again','talkId':[1]}})
            export.side_effect=repair
            with patch.object(self.store,'save') as save:self.assertTrue(playback_repair.repair(self.store,self.id));self.assertEqual(save.call_args.args[0]['talks']['1']['audio'],3)
    def test_asset_index_update_reuses_unchanged_core_catalog(self):
        from storage_paths import game_cache
        import catalog_reader
        root=game_cache(self.store.game);root.mkdir(parents=True,exist_ok=True)
        path=root/'game-catalog.json';path.write_bytes(b.json_bytes({'tables':{'PaperCfg':{},'GiftEvtCfg':{}},'persons':{'1':{'id':1}}}))
        assets=root/'asset-map.json';assets.write_bytes(b.json_bytes({'assetMap':{'a':'a.png'}}))
        self.store.catalog()
        original=catalog_reader.read_catalog
        def guarded(p):
            self.assertNotEqual(Path(p),path,'unchanged core must not be reparsed for each asset update')
            return original(p)
        assets.write_bytes(b.json_bytes({'assetMap':{'b':'longer.png'}}))
        with patch('catalog_reader.read_catalog',side_effect=guarded):
            current=self.store.catalog();self.assertEqual(current['assetMap'],{'b':'longer.png'});self.assertIn('1',current['persons'])
        path.write_bytes(b.json_bytes({'tables':{'PaperCfg':{},'GiftEvtCfg':{}},'persons':{'2':{'id':2}}}))
        self.assertIn('2',self.store.catalog()['persons'])

if __name__=='__main__':unittest.main()
