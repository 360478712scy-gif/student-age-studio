import isolate  # noqa: F401  never the settings of whoever runs this
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from workspace import shut
import server
import backups

class BackupLocationTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(prefix='studio-backup-test-');self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve()
        self.store=server.StudioStore(self.root/'Mods',self.root/'Workshop',self.root/'Game',asset_settings_path=self.root/'assets.json',backup_root=self.root/'Backups',migrate_cache=False)
        self.project=self.store.project(self.store.create('备份测试')['id'])
    def test_move_and_restart_preserves_old_and_new_snapshots(self):
        manager=self.store.backups
        manager.fixed_root=None
        manager.location_path=self.root/'user/backup-location.json'
        original=manager.create({'projectId':self.project.id,'requestId':'before_move'})
        manager.configure({'autoCleanup':False})
        target=(self.root/'新备份').resolve()
        result=manager.configure({'path':str(target)})
        self.assertFalse(result['autoCleanup'])
        self.assertTrue(Path(original['modPath']).is_dir())
        newer=manager.create({'projectId':self.project.id,'requestId':'after_move'})
        self.assertTrue(Path(newer['modPath']).is_relative_to(target))
        with patch.object(backups,'settings_path',return_value=self.root/'user/game.json'),patch.dict(os.environ,{'STUDIO_BACKUP_ROOT':''}):
            restarted=backups.ModBackups(self.store,manager.api)
            self.assertEqual(restarted.root,target)
            self.assertFalse(restarted.settings()['autoCleanup'])
        self.assertEqual(len(manager.status(self.project.id)['backups']),1)

    def test_invalid_destination_keeps_current_location_and_backup(self):
        manager=self.store.backups;old=manager.root
        original=manager.create({'projectId':self.project.id,'requestId':'safe_backup'})
        file=self.root/'file';file.write_text('keep')
        for target in ['', 'relative',str(self.root),str(self.store.mods),str(self.project.path/'Nested'),str(file),original['modPath']]:
            with self.assertRaises(Exception):manager.configure({'path':target})
            self.assertEqual(manager.root,old)
            self.assertTrue(Path(original['modPath']).is_dir())
        self.assertEqual(file.read_text(),'keep')

    def test_automatic_backup_is_off_by_default_and_can_be_enabled(self):
        manager=self.store.backups
        self.assertFalse(manager.settings()['autoBackup'])
        skipped=manager.create({'projectId':self.project.id,'kind':'automatic','requestId':'open_default'})
        self.assertEqual(skipped,{'skipped':True})
        self.assertEqual(manager.status(self.project.id)['backups'],[])
        manual=manager.create({'projectId':self.project.id,'requestId':'manual_default'})
        self.assertTrue(Path(manual['modPath']).is_dir())
        enabled=manager.configure({'autoBackup':True})
        self.assertTrue(enabled['autoBackup']);self.assertTrue(enabled['autoCleanup'])
        automatic=manager.create({'projectId':self.project.id,'kind':'automatic','requestId':'open_enabled'})
        self.assertTrue(Path(automatic['modPath']).is_dir())
        # Changing another setting keeps the choice.
        self.assertTrue(manager.configure({'autoCleanup':False})['autoBackup'])
        with self.assertRaises(Exception):manager.configure({'autoBackup':'yes'})

    # Any other switch wrote the usual folder in the place of the one that could not be read, and the usual choices in the place of the author's.
    def test_a_folder_that_cannot_be_read_is_only_replaced_by_another_folder(self):
        manager=self.store.backups;manager.fixed_root=None;place=manager.location_path=self.root/'user/backup-location.json'
        first,second=self.root/'甲',self.root/'乙';manager.configure({'path':str(first)});before=place.read_bytes()
        def start():
            with patch.object(backups,'settings_path',return_value=self.root/'user/game.json'),patch.dict(os.environ,{'STUDIO_BACKUP_ROOT':''}):return backups.ModBackups(self.store,manager.api)
        with shut(place):blind=start();blind.configure({'autoBackup':True})
        self.assertEqual((blind.root,place.read_bytes(),start().root),(self.root/'user/ModBackups',before,first))
        with shut(place,moves=False),self.assertRaisesRegex(server.ApiError,'^无法读取备份位置，原文件已保留：没有访问权限。$'):blind.configure({'path':str(second)})
        self.assertEqual((blind.root,place.read_bytes(),(second/'settings.json').exists()),(self.root/'user/ModBackups',before,False),'nothing is written at all')
        with shut(place):blind.configure({'path':str(second)})
        self.assertEqual((start().root,place.with_name(place.name+'.damaged').read_bytes()),(second,before))

    def test_no_backup_goes_while_nobody_can_read_whether_it_may(self):
        manager=self.store.backups;manager.configure({'autoCleanup':False});choices=manager.root/'settings.json';before=choices.read_bytes()
        kept=lambda:len(manager.status(self.project.id)['backups'])
        for n in range(6):manager.create({'projectId':self.project.id,'requestId':f'backup_{n}'})
        with shut(choices,moves=False):
            manager.create({'projectId':self.project.id,'requestId':'backup_6'});self.assertEqual((kept(),manager.settings()['autoCleanup']),(7,False))
            with self.assertRaisesRegex(server.ApiError,'^无法读取备份设置，原文件已保留：没有访问权限。$'):manager.configure({'autoBackup':True})
        self.assertEqual(choices.read_bytes(),before)
        with shut(choices):manager.configure({'autoBackup':True})
        now=manager.settings();self.assertEqual((now['autoBackup'],now['autoCleanup'],kept(),choices.with_name('settings.json.damaged').read_bytes()),(True,False,7,before))
        choices.write_bytes(b'{"autoCleanup": fal');self.assertFalse(manager.settings()['autoCleanup'],'a damaged file does not say it either')
        choices.unlink();self.assertTrue(manager.settings()['autoCleanup'],'without a file the usual choice counts')

if __name__=='__main__':unittest.main()
