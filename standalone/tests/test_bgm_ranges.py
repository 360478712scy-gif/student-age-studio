"""Native audio round trips: range boundaries, continuation and external edits."""
import copy
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import server as b
import playback_repair
from native_audio import export, reconcile

class BgmRanges(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);root=Path(tmp.name)
        env=patch.dict(os.environ,{'STUDIO_USER_DATA_ROOT':str(root/'User'),'STUDIO_CACHE_ROOT':str(root/'Cache')});env.start();self.addCleanup(env.stop)
        self.store=b.StudioStore(root/'Mods',root/'Workshop',root/'Game',asset_settings_path=root/'assets.json')
        self.id=self.store.create('BGM ranges')['id'];self.project=self.store.project(self.id);self.cfg=self.project.path/'Cfgs/zh-cn'
        self.rows={str(i):{'id':i,'content':'line '+str(i),'audio':0,'nextTalk':[i+1] if i<8 else [],'nextTalk2':[],'option':[]} for i in range(1,9)}
        self.write('TalkCfg',self.rows);self.write('EvtCfg',{'1':{'id':1,'title':'BGM','talkId':[1]}})
        self.write('AudioCfg',{'7':{'id':7,'type':1,'url':'bgm/a'},'8':{'id':8,'type':1,'url':'bgm/b'}})
    def write(self,name,rows):(self.cfg/(name+'.json')).write_bytes(b.json_bytes(rows))
    def group(self,name,audio,ids):return {'id':name,'audioId':audio,'talkIds':ids,'loop':True,'volume':1}
    def save(self,**payload):return self.store.save({'projectId':self.id,'revision':self.store.revision(self.project),**payload})
    def native(self):return {k:r['audio'] for k,r in b.read_json(self.cfg/'TalkCfg.json').items()}
    def test_save_repeat_reopen_and_text_change_keep_only_entry_directive(self):
        cues={'version':1,'sfx':{},'bgm':[self.group('first',7,[1,2,3,4])]}
        self.save(audioCues=cues)
        self.assertEqual(self.native(),{str(i):7 if i==1 else 0 for i in range(1,9)})
        loaded=self.store.load(self.id);self.assertEqual(loaded['audioCues']['bgm'][0]['talkIds'],[1,2,3,4])
        # Live draft's continuation zeros must not drop the music on a later save.
        row=copy.deepcopy(self.rows['1']);row['content']='edited again'
        self.save(talkPatch={'version':1,'upsert':{'1':row},'deleted':[]})
        self.assertEqual(self.native()['1'],7)
        self.save(audioCues=cues)
        self.assertEqual(self.native()['1'],7)
        self.assertTrue(all(self.native()[str(i)]==0 for i in range(2,9)))
    def test_shorten_remove_and_continue_do_not_leave_replay_commands(self):
        self.save(audioCues={'sfx':{},'bgm':[self.group('a',7,list(range(1,9)))]})
        self.save(audioCues={'sfx':{},'bgm':[self.group('a',7,[1,2,3]),self.group('zero',0,[4,5]),self.group('b',8,[6,7])]})
        self.assertEqual(self.native(),{'1':7,'2':0,'3':0,'4':0,'5':0,'6':8,'7':0,'8':0})
        self.assertEqual([g['audioId'] for g in self.store.load(self.id)['audioCues']['bgm']],[7,0,8])
        self.save(audioCues={'sfx':{},'bgm':[]})
        self.assertEqual(set(self.native().values()),{0})
    def test_external_native_editor_change_wins(self):
        self.save(audioCues={'sfx':{},'bgm':[self.group('a',7,[1,2,3]),self.group('zero',0,[4])]})
        rows=b.read_json(self.cfg/'TalkCfg.json');rows['1']['audio']=0;rows['4']['audio']=8;self.write('TalkCfg',rows)
        cues=self.store.load(self.id)['audioCues'];self.assertEqual(cues['bgm'][0]['talkIds'],[2,3]);self.assertEqual(len(cues['bgm']),1)
        self.save(talkPatch={'version':1,'upsert':{'5':{**rows['5'],'content':'only text'}},'deleted':[]})
        self.assertEqual(self.native()['1'],0);self.assertEqual(self.native()['4'],8)
    def test_branches_and_independent_entry_keep_bgm(self):
        rows=copy.deepcopy(self.rows);rows['1']['nextTalk']=[2,3];rows['2']['nextTalk']=[4];rows['3']['nextTalk']=[4]
        cues={'sfx':{},'bgm':[self.group('a',7,[1,2,4]),self.group('b',8,[3])]}
        export(cues,{},rows,{}, {},{'1':{'talkId':[1]},'2':{'talkId':[2]}},{})
        self.assertEqual([rows[str(i)]['audio'] for i in range(1,5)],[7,7,8,7])
    def test_null_effects_are_read_as_empty_without_rewriting_rows(self):
        rows=copy.deepcopy(self.rows);rows['1']['effect']=None;rows['2']['effect']=[[1163,10,7,0,-1,0]]
        before=copy.deepcopy(rows)
        plan=export({'sfx':{},'bgm':[]},{},rows,{}, {},{'1':{'talkId':[1]}},{})
        self.assertEqual(rows,before)
        self.assertEqual(plan['musicPossible'],{str(i) for i in range(2,9)})
    def test_same_music_after_zero_or_gap_does_not_restart(self):
        self.save(audioCues={'sfx':{},'bgm':[self.group('a',7,[1,2]),self.group('zero',0,[3]),self.group('a2',7,[5,6]),self.group('b',8,[7,8])]})
        self.assertEqual(self.native(),{'1':7,'2':0,'3':0,'4':0,'5':0,'6':0,'7':8,'8':0})

    def test_the_return_of_the_season_stays_on_its_line_inside_and_outside_a_range(self):
        # audio -1: the piece plays on to the end of the story, then the season's music is back at once.
        cues={'sfx':{},'bgm':[self.group('a',7,list(range(1,9)))]};last={**self.rows['8'],'audio':-1}
        self.save(audioCues=cues);self.save(talkPatch={'version':1,'upsert':{'8':last},'deleted':[]})
        there={'1':7,**{str(i):0 for i in range(2,8)},'8':-1}
        for n in range(3):
            self.assertEqual(self.native(),there);loaded=self.store.load(self.id)
            self.assertEqual(loaded['audioCues']['bgm'][0]['talkIds'],list(range(1,9)));self.assertEqual(loaded['talks']['8']['audio'],-1)
            self.assertFalse(playback_repair.repair(self.store,self.id),'opening the mod changes nothing');self.save(talks=loaded['talks'],audioCues=loaded['audioCues'])
        # The range ends earlier, then goes: neither is a reason to forget the ending.
        self.save(audioCues={'sfx':{},'bgm':[self.group('a',7,[1,2,3])]});self.assertEqual(self.native()['8'],-1)
        self.save(audioCues={'sfx':{},'bgm':[]});self.save(talkPatch={'version':1,'upsert':{'2':{**self.rows['2'],'content':'x'}},'deleted':[]});self.assertEqual(self.native(),{**{str(i):0 for i in range(1,8)},'8':-1})
        # In the middle of a range it does not make the piece begin again behind it.
        self.save(talkPatch={'version':1,'upsert':{'8':self.rows['8'],'4':{**self.rows['4'],'audio':-1}},'deleted':[]});self.save(audioCues=cues)
        self.assertEqual(self.native(),{'1':7,'2':0,'3':0,'4':-1,'5':0,'6':0,'7':0,'8':0})
        # A line that starts a piece has no room for it.
        self.save(audioCues={'sfx':{},'bgm':[self.group('a',7,[4,5])]});self.assertEqual(self.native()['4'],7)
    def test_a_piece_begins_on_the_first_line_that_has_words(self):
        # NewTalkView.RefreshTalk goes on from an empty line before it looks at the music.
        rows=copy.deepcopy(self.rows);rows['1']['content']=rows['4']['content']=''
        cues={'sfx':{},'bgm':[self.group('a',7,[1,2,3,4,5]),self.group('b',8,[6,7])]};export(cues,{},rows,{},{},{'1':{'talkId':[1]}},{})
        self.assertEqual([rows[str(i)]['audio'] for i in range(1,9)],[0,7,0,0,0,8,0,0])
        rows=copy.deepcopy(self.rows);rows['4']['content']=None
        cues={'sfx':{},'bgm':[self.group('a',7,[1,2,3]),self.group('b',8,[4,5])]};export(cues,{},rows,{},{},{'1':{'talkId':[1]}},{})
        self.assertEqual([rows[str(i)]['audio'] for i in range(1,7)],[7,0,0,0,8,0])
    def test_a_piece_of_its_own_volume_keeps_the_ending(self):
        rows={**self.rows,'8':{**self.rows['8'],'audio':-1}}
        self.save(talkPatch={'version':1,'upsert':{'8':rows['8']},'deleted':[]});self.save(audioCues={'sfx':{},'bgm':[{**self.group('a',7,list(range(1,9))),'volume':.5}]})
        self.assertEqual(self.native()['8'],-1);loaded=self.store.load(self.id);self.save(talks=loaded['talks'],audioCues=loaded['audioCues']);self.assertEqual(self.native()['8'],-1)
    def test_silence_is_real_reusable_mod_audio_and_zero_continues_it(self):
        import wave
        first=self.store.silent_bgm({'projectId':self.id,'revision':self.store.revision(self.project)})
        self.assertEqual(first['row']['type'],1)
        with wave.open(str(self.project.path/first['assetPath']),'rb') as audio:
            self.assertEqual(audio.getnframes()/audio.getframerate(),2)
            self.assertFalse(any(audio.readframes(audio.getnframes())))
        again=self.store.silent_bgm({'projectId':self.id,'revision':first['revision']})
        self.assertEqual(first['id'],again['id']);self.assertTrue(again['reused'])
        self.assertEqual(first['revision'],again['revision'])
        self.save(audioCues={'sfx':{},'bgm':[self.group('music',7,[1]),self.group('silent',first['id'],[2,3]),self.group('continue',0,[4,5]),self.group('back',8,[6,7,8])]})
        self.assertEqual(self.native(),{'1':7,'2':first['id'],'3':0,'4':0,'5':0,'6':8,'7':0,'8':0})
        self.assertEqual(self.store.load(self.id)['audioCues']['bgm'][1]['audioId'],first['id'])
        with self.assertRaises(b.ApiError):self.store.silent_bgm({'projectId':self.id,'revision':first['revision']})

    def test_unfinished_sound_or_volume_saves_draft_without_changing_native_audio(self):
        for cues in [{'sfx':{'1':[{'audioId':0}]},'bgm':[]},{'sfx':{},'bgm':[{**self.group('zero',0,[1]),'volume':2}]}]:
            import save_review
            before=self.native()
            result=save_review.perform(lambda payload:self.save(**payload),{'audioCues':cues},b.ApiError)
            self.assertTrue(result['warnings'])
            self.assertEqual(self.native(),before)
            self.assertEqual(self.store.load(self.id)['audioCues']['sfx'],cues['sfx'])
            self.assertEqual(self.store.load(self.id)['audioCues']['bgm'],cues['bgm'])

if __name__=='__main__':unittest.main()
