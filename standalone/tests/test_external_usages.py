"""Native CFG trigger/save regressions; temporary Mods only, no installed game needed."""
import isolate  # noqa: F401  never the settings of whoever runs this
import copy
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import server as b
import external_dialogues as ext
import external_usages as usage

class ExternalUsesTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        root=Path(self.tmp.name)
        env=patch.dict(os.environ,{'STUDIO_CACHE_ROOT':str(root/'Cache')});env.start();self.addCleanup(env.stop)
        self.store=b.StudioStore(root/'Mods',root/'Workshop',root/'Game')
        self.ident=self.store.create('用途测试')['id'];self.project=self.store.project(self.ident)
        self.write('TalkCfg',{'9001':{'id':9001,'content':'开场','nextTalk':[9002],'future':{'keep':9}},'9002':{'id':9002,'content':'下一句','nextTalk':[]}})
        self.write('PersonCfg',{'3':{'id':3,'name':'人物甲'},'4':{'id':4,'name':'人物乙'}})
        self.write('ItemCfg',{'10':{'id':10,'name':'礼物','value':10,'future':7}})
        self.write('PersonGrowCfg',{'3':{'id':3,'minigame':7},'4':{'id':4,'minigame':7}})
        self.write('MinigameCfg',{'7':{'id':7,'name':'已在人物绑定的游戏'}})
        self.write('MinigameActionCfg',{str(700+i):{'id':700+i,'startTalk':0,'winTalk':0,'loseTalk':0,'parms':[3,7],'effect':[[1,100,3]]} for i in range(1,6)})
    def write(self,name,rows):b.atomic_write(self.project.path/'Cfgs/zh-cn'/f'{name}.json',b.json_bytes(rows))
    def read(self,name):return b.read_json(self.project.path/'Cfgs/zh-cn'/f'{name}.json',{})
    def use(self,kind,**kw):return dict(id='use-'+kind,kind=kind,entryId=9001,gender='both',params={},**kw)
    def request(self,uses):
        d=ext.load(self.store,self.ident,b)
        return dict(projectId=self.ident,revision=d['revision'],talks=d['talks'],folders={'one':{'name':'夹子','talkIds':[9001,9002],'uses':uses}})
    def save(self,uses):return ext.save(self.store,self.request(uses),b)
    def test_idle_authored_background_survives_save_and_default_reset(self):
        self.write('BgCfg',{'100':{'id':100,'name':'教室'},'101':{'id':101,'name':'花园'}})
        self.write('InteractCfg',{'900':{'id':900,'npc':3,'talkId':9001,'map':[]}})
        for background in [101,-1,-2,0]:
            with self.subTest(background=background):
                doc=self.store.load(self.ident);line=copy.deepcopy(doc['talks']['9001']);line['bg']=background
                untouched=copy.deepcopy(doc['talks']['9002'])
                self.store.save(dict(projectId=self.ident,revision=doc['revision'],talkPatch={'version':1,'upsert':{'9001':line},'deleted':[]}))
                actual=self.read('TalkCfg')
                self.assertEqual(actual['9001']['bg'],background)
                self.assertEqual(actual['9001']['future'],{'keep':9})
                self.assertEqual(actual['9002'],untouched)

    def test_shared_editor_patch_preserves_old_graph_and_usage(self):
        self.save([self.use('mini-start',npc=3,level=1)])
        rows=self.read('TalkCfg');rows['9001'].update(bg=101,audio=8123,screenEffect=[4001,7],future={'nested':[1,{'keep':True}]})
        self.write('TalkCfg',rows)
        before=copy.deepcopy(rows);binding=copy.deepcopy(self.read('MinigameActionCfg'))
        metadata=ext.load(self.store,self.ident,b,metadata=True)
        self.assertNotIn('talks',metadata)
        groups=metadata['folders'];groups['one']['sequence']=False;groups['one']['name']='新界面改名'
        groups['one']['futureFolder']={'keep':9}
        changed=copy.deepcopy(rows['9002']);changed['content']='仅改台词'
        self.store.save(dict(projectId=self.ident,revision=metadata['revision'],talkPatch={'version':1,'upsert':{'9002':changed},'deleted':[]},externalDialogueFolders=groups,externalDialogueIds=metadata['talkIds']))
        expected=copy.deepcopy(before);expected['9002']=changed
        self.assertEqual(self.read('TalkCfg'),expected)
        self.assertEqual(self.read('MinigameActionCfg'),binding)
        saved=ext.load(self.store,self.ident,b,metadata=True)
        self.assertEqual(saved['folders']['one']['futureFolder'],{'keep':9})
        # Reuse the in-memory folder after a save, then reopen: no stale binding loss.
        groups['one']['name']='再次改名'
        self.store.save(dict(projectId=self.ident,revision=saved['revision'],externalDialogueFolders=groups))
        self.assertEqual(self.read('TalkCfg'),expected)
        self.assertEqual(self.read('MinigameActionCfg'),binding)
        self.assertEqual(ext.load(self.store,self.ident,b)['folders']['one']['uses'][0]['entryId'],9001)

    def test_parameter_contract_uses_current_schema_even_with_old_catalog(self):
        with patch.object(self.store, 'catalog', return_value={'schemas':{}}):
            schema=self.store.table_schema('MinigameActionCfg')
            self.assertTrue(schema['editExistingOnly'])
            self.assertTrue(next(f for f in schema['fields'] if f['name']=='parms')['visualList'])
            self.assertFalse(self.store.table_schema('LovePhotoboothCfg')['nativePage'])
        previous=self.read('MinigameActionCfg');rows=copy.deepcopy(previous);rows['701']['parms'][0]=9
        self.store.table_save(dict(projectId=self.ident,revision=self.store.revision(self.project),name='MinigameActionCfg',scope='local',rows=rows))
        actual=self.read('MinigameActionCfg');self.assertEqual(set(actual),set(previous));self.assertEqual(actual['701']['parms'],[9,7])
        self.assertEqual(actual['702'],previous['702'])

    def test_mini_parameters_and_bindings_preserve_other_stage_fields(self):
        before=self.read('MinigameActionCfg')
        u=self.use('mini-start',npc=3,level=5)
        u['baseParams']={'cost':0,'needRelation':0,'mode':0,'parms':[3,7],'effect':[[1,100,3]]}
        u['params']={**copy.deepcopy(u['baseParams']),'cost':8,'parms':[9,7]}
        self.save([u])
        after=self.read('MinigameActionCfg')
        self.assertEqual(after['705']['startTalk'],9001)
        self.assertEqual(after['705']['cost'],8)
        self.assertEqual(after['705']['parms'],[9,7])
        self.assertEqual(after['705']['effect'],before['705']['effect'])
        self.assertEqual(after['705']['winTalk'],0)
        self.assertEqual(after['704'],before['704'])

    def test_mini_orphan_person_saves_draft_without_native_binding(self):
        self.write('PersonCfg',{'4':{'id':4,'name':'人物乙'}})
        before=self.read('MinigameActionCfg')
        result=self.save([self.use('mini-start',npc=3,level=1)])
        self.assertTrue(any('人物不存在' in issue for issue in result['warnings']))
        self.assertEqual(result['folders']['one']['uses'][0]['npc'],3)
        self.assertEqual(self.read('MinigameActionCfg'),before)

    def test_gift_native_selection_and_next_dialogue(self):
        d=self.save([self.use('gift',npc=3,item=10,giftMode=0)])
        row=next(iter(self.read('GiftEvtCfg').values()))
        # BagMgr.GetGiftEvtCfgId / TryShowGiftEvt uses item, npc slot, then gender slot.
        self.assertEqual(row['item'],10);slot=row['npc'].index(3)
        self.assertEqual(row['talkId'][slot],[9001]);self.assertEqual(row['type'][slot],0);self.assertEqual(row['cond'],[])
        self.assertEqual(self.read('TalkCfg')['9001']['nextTalk'],[9002]);self.assertEqual(self.read('TalkCfg')['9001']['future'],{'keep':9})
        again=self.save(d['folders']['one']['uses']);self.assertEqual(again['folders'],d['folders'])
        self.assertEqual(len(self.read('GiftEvtCfg')),1)
    def test_ordered_folder_relinks_native_chain_and_trigger_without_extra_rows(self):
        p=self.request([self.use('gift',npc=3,item=10,giftMode=0)])
        p['folders']['one'].update(sequence=True,talkIds=[9002,9001])
        p['talks']['9002'].update(check=[[1,101,1]],effect=[[1,100,3]])
        d=ext.save(self.store,p,b)
        rows=self.read('TalkCfg');self.assertEqual(set(rows),{'9001','9002'})
        self.assertEqual(rows['9002']['nextTalk'],[9001]);self.assertEqual(rows['9001']['nextTalk'],[])
        self.assertEqual(rows['9002']['check'],[[1,101,1]]);self.assertEqual(rows['9002']['effect'],[[1,100,3]])
        gift=next(iter(self.read('GiftEvtCfg').values()));self.assertEqual(gift['talkId'],[[9002]])
        self.assertEqual(d['folders']['one']['uses'][0]['entryId'],9002)
        p=dict(projectId=self.ident,revision=d['revision'],talks=d['talks'],folders=d['folders'])
        p['folders']['one']['talkIds']=[9001,9002]
        ext.save(self.store,p,b)
        self.assertEqual(next(iter(self.read('GiftEvtCfg').values()))['talkId'],[[9001]])
        self.assertEqual(self.read('TalkCfg')['9001']['future'],{'keep':9})

    def test_existing_multi_recipient_gift_preserves_other_slots_and_fields(self):
        self.write('GiftEvtCfg',{'55':{'id':55,'item':10,'npc':[4,3],'talkId':[[8001,8002],[8011,8012]],'type':[1,0],'cond':[],'future':42}})
        d=self.save([self.use('gift',npc=3,item=10,giftMode=1,gender_override='unused')])
        row=self.read('GiftEvtCfg')['55'];self.assertEqual(row['talkId'],[[8001,8002],[9001]])
        self.assertEqual(row['npc'],[4,3]);self.assertEqual(row['future'],42);self.assertEqual(row['type'],[1,1])
        self.save([]);self.assertEqual(self.read('GiftEvtCfg')['55']['talkId'],[[8001,8002],[8011,8012]])
    def test_mini_all_five_levels_all_three_stages_resolve_from_person(self):
        uses=[self.use(kind,npc=3,level=level) for level in range(1,6) for kind in ('mini-start','mini-win','mini-lose')]
        for i,u in enumerate(uses):u['id']=str(i)
        self.save(uses)
        for level in range(1,6):
            row=self.read('MinigameActionCfg')[str(700+level)]
            self.assertEqual([row[k] for k in ('startTalk','winTalk','loseTalk')],[9001]*3)
            self.assertEqual(row['parms'],[3,7]);self.assertEqual(row['effect'],[[1,100,3]])
        self.assertEqual(self.read('PersonGrowCfg')['3']['minigame'],7)
    def test_missing_game_or_stage_and_sixth_level_save_drafts_without_binding(self):
        before=self.read('MinigameActionCfg')
        for npc,level in ((3,6),(3,0),(999,1)):
            result=self.save([self.use('mini-start',npc=npc,level=level)])
            self.assertTrue(result['warnings']);self.assertEqual(result['folders']['one']['uses'][0]['level'],level)
            self.assertEqual(self.read('MinigameActionCfg'),before)
        self.write('MinigameActionCfg',{'701':before['701']})
        result=self.save([self.use('mini-start',npc=3,level=5)]);self.assertTrue(result['warnings'])
        self.assertEqual(self.read('MinigameActionCfg'),{'701':before['701']})
    def test_shared_game_conflict_saves_text_and_draft_without_binding(self):
        one=self.use('mini-start',npc=3,level=1);two=self.use('mini-start',npc=4,level=1);two['id']='two'
        p=self.request([one,two]);p['talks']['9001']['content']='unfinished binding text'
        result=ext.save(self.store,p,b);self.assertTrue(result['warnings'])
        self.assertEqual(self.read('TalkCfg')['9001']['content'],'unfinished binding text');self.assertEqual(self.read('MinigameActionCfg')['701']['startTalk'],0)
        self.assertEqual(result['folders']['one']['uses'],[one,two])
    def test_duplicate_gift_rules_not_silently_shadowed(self):
        self.write('GiftEvtCfg',{str(i):{'id':i,'item':10,'npc':[3],'talkId':[[i]],'cond':[]} for i in (1,2)})
        result=self.save([self.use('gift',npc=3,item=10,giftMode=0)]);self.assertTrue(result['warnings'])
        self.assertEqual(self.read('GiftEvtCfg')['1']['talkId'],[[1]])
    def test_gender_branch_keeps_other_entry_and_unlinks(self):
        self.write('IntentCfg',{'1':{'id':1,'finishTalk':[8011,8012],'reward':[[1,2,3]]}})
        u=self.use('goal-finish',recordId=1);u['gender']='female';self.save([u])
        self.assertEqual(self.read('IntentCfg')['1']['finishTalk'],[8011,9001])
        self.save([]);self.assertEqual(self.read('IntentCfg')['1']['finishTalk'],[8011,8012])
    def test_negotiation_phase_does_not_shift_other_phases(self):
        self.write('NegotiationCfg',{'1':{'id':1,'talks':[8001,8002,8003],'talks2':[]}})
        self.save([self.use('negotiation-talks2-1',recordId=1)])
        r=self.read('NegotiationCfg')['1'];self.assertEqual(r['talks'],[8001,8002,8003]);self.assertEqual(r['talks2'],[8001,9001,8003])
    def test_answer_parallel_arrays_preserve_other_answers(self):
        self.write('TalkInputMinigameCfg',{'1':{'id':1,'inputs':['甲','乙'],'jumps':[[8001],[8002]],'talkId':[8003]}})
        self.save([self.use('input-match',recordId=1,answer='乙')])
        r=self.read('TalkInputMinigameCfg')['1'];self.assertEqual(r['inputs'],['甲','乙']);self.assertEqual(r['jumps'],[[8001],[9001]]);self.assertEqual(r['talkId'],[8003])
    def test_foreign_edit_conflict_can_detach_without_overwriting(self):
        d=self.save([self.use('mini-start',npc=3,level=1)])
        r=self.read('MinigameActionCfg');r['701']['startTalk']=9999;self.write('MinigameActionCfg',r)
        result=self.save(d['folders']['one']['uses']);self.assertTrue(result['warnings'])
        self.assertEqual(self.read('MinigameActionCfg')['701']['startTalk'],9999)
        self.save([]);self.assertEqual(self.read('MinigameActionCfg')['701']['startTalk'],9999)
    def test_bound_entry_deletion_saves_draft_and_keeps_safe_deletion_redirect(self):
        d=self.save([self.use('mini-start',npc=3,level=1)])
        p=self.request(d['folders']['one']['uses']);del p['talks']['9001'];p['folders']['one']['talkIds']=[9002]
        result=ext.save(self.store,p,b);self.assertTrue(result['warnings'])
        self.assertNotIn('9001',self.read('TalkCfg'))
        self.assertEqual(self.read('MinigameActionCfg')['701']['startTalk'],9002)
        self.assertEqual(result['folders']['one']['uses'][0]['entryId'],9001)
    def test_sequence_batch_deletion_reassigns_gift_and_minigame_then_unlinks(self):
        rows=self.read('TalkCfg');rows['9002']['nextTalk']=[9003]
        rows['9003']={'id':9003,'content':'保留末句','nextTalk':[],'future':'keep'};self.write('TalkCfg',rows)
        p=self.request([self.use('gift',npc=3,item=10,giftMode=0),self.use('mini-start',npc=3,level=5)])
        p['folders']['one'].update(talkIds=[9001,9002,9003],sequence=True)
        d=ext.save(self.store,p,b)
        p=dict(projectId=self.ident,revision=d['revision'],talks=d['talks'],folders=d['folders'])
        del p['talks']['9001'];del p['talks']['9002'];p['folders']['one']['talkIds']=[9003]
        for u in p['folders']['one']['uses']:u['entryId']=9003
        d=ext.save(self.store,p,b)
        self.assertEqual(self.read('MinigameActionCfg')['705']['startTalk'],9003)
        gifts=list(self.read('GiftEvtCfg').values());self.assertEqual(gifts[0]['talkId'],[[9003]])
        self.assertEqual(self.read('TalkCfg')['9003']['future'],'keep')
        p=dict(projectId=self.ident,revision=d['revision'],talks={},folders=d['folders'])
        p['folders']['one'].update(talkIds=[],uses=[]);ext.save(self.store,p,b)
        self.assertEqual(self.read('MinigameActionCfg')['705']['startTalk'],0)
        self.assertFalse(self.read('TalkCfg'))

    def test_batch_deletion_does_not_hide_foreign_binding_change(self):
        d=self.save([self.use('mini-start',npc=3,level=1)])
        r=self.read('MinigameActionCfg');r['701']['startTalk']=9002;self.write('MinigameActionCfg',r)
        p=self.request(d['folders']['one']['uses']);del p['talks']['9001']
        p['folders']['one']['talkIds']=[9002];p['folders']['one']['uses'][0]['entryId']=9002
        result=ext.save(self.store,p,b);self.assertTrue(result['warnings'])
        self.assertNotIn('9001',self.read('TalkCfg'))
        self.assertEqual(self.read('MinigameActionCfg')['701']['startTalk'],9002)
    def test_existing_event_callback_keeps_folder_visible_after_save(self):
        self.write('EvtCfg',{'7':{'id':7,'talkId':[7001]}})
        rows=self.read('TalkCfg');rows['7001']={'id':7001,'content':'事件','option':[71]};self.write('TalkCfg',rows)
        self.write('OptionCfg',{'71':{'id':71,'talkId':[],'talkId2':[],'future':7}})
        d=self.save([self.use('OptionCfg-success',recordId=71)])
        self.assertIn('9001',d['talks']);self.assertNotIn('7001',d['talks'])
        self.assertEqual(d['folders']['one']['talkIds'],[9001,9002]);self.save(d['folders']['one']['uses'])
        p=self.request([]);p['folders']={};d=ext.save(self.store,p,b)
        self.assertIn('9001',d['talks']);self.assertIn('9002',d['talks']);self.assertEqual(d['folders'],{})
    def test_stale_revision_rejected(self):
        p=self.request([self.use('mini-start',npc=3,level=1)])
        self.write('ItemCfg',{'10':{'id':10,'value':11}})
        with self.assertRaises(b.ApiError) as e:ext.save(self.store,p,b)
        self.assertEqual(e.exception.status,409);self.assertEqual(self.read('MinigameActionCfg')['701']['startTalk'],0)
    def test_reserved_dead_cfg_saves_draft_without_working_trigger(self):
        result=self.save([self.use('love-greeting',recordId=1)])
        self.assertTrue(result['warnings']);self.assertEqual(result['folders']['one']['uses'][0]['kind'],'love-greeting')
        self.assertEqual(self.read('LoveGreetingCfg'),{})

    def test_rename_updates_real_refs_and_binding_ledger(self):
        self.save([self.use('mini-start',npc=3,level=1)])
        self.store.record_ids.rename({'projectId':self.ident,'revision':self.store.revision(self.project),'table':'TalkCfg','oldId':9001,'newId':9011})
        d=ext.load(self.store,self.ident,b);u=d['folders']['one']['uses'][0]
        self.assertEqual(u['entryId'],9011);self.assertEqual(u['_target']['written'],9011)
        self.assertEqual(self.read('MinigameActionCfg')['701']['startTalk'],9011)
        p=dict(projectId=self.ident,revision=d['revision'],talks=d['talks'],folders=d['folders'])
        ext.save(self.store,p,b)
        for table,field,value in [('TalkInputMinigameCfg','jumps',[[9001,99]]),('NegotiationCfg','talks',[99,9001,44]),('LoveDrawCfg','talkId',[9001])]:
            revised=self.store.record_ids.rewrite(table,{'1':{'id':1,field:value}},{'TalkCfg':{'9001':9011}})
            self.assertNotIn('9001',str(revised))
    def test_readonly_cannot_bind(self):
        readonly=self.store.workshop/'ReadOnly';(readonly/'Cfgs/zh-cn').mkdir(parents=True)
        b.atomic_write(readonly/'manifest.json',b.json_bytes({'name':'只读模组'}))
        b.atomic_write(readonly/'Cfgs/zh-cn/TalkCfg.json',b.json_bytes(self.read('TalkCfg')))
        project=next(p for p in self.store.projects() if p.readonly)
        with self.assertRaises(b.ApiError):ext.save(self.store,dict(projectId=project.id,revision=self.store.revision(project),talks=self.read('TalkCfg'),folders={}),b)
    def test_person_binding_change_moves_stage_entry_without_editing_game_choice(self):
        d=self.save([self.use('mini-start',npc=3,level=1)])
        self.write('PersonGrowCfg',{'3':{'id':3,'minigame':8}})
        self.write('MinigameCfg',{'7':{'id':7},'8':{'id':8}})
        rows=self.read('MinigameActionCfg');rows['801']={'id':801,'startTalk':77};self.write('MinigameActionCfg',rows)
        self.save(d['folders']['one']['uses'])
        self.assertEqual(self.read('MinigameActionCfg')['701']['startTalk'],0)
        self.assertEqual(self.read('MinigameActionCfg')['801']['startTalk'],9001)

if __name__=='__main__':unittest.main()
