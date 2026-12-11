import unittest
from unittest.mock import AsyncMock
from layout_copy import layout_for, transfer, TransferError, device_address

def info(cols=8, page='source'):
    return {'grid_max_cols':cols, 'grid_max_rows':6, 'deck':{'schema':1,'theme':page,'led':{'entity':page},'pages':[{'id':page,'layouts':{'landscape':{'cols':8,'rows':4}},'tiles':[]}]}}

class LayoutTests(unittest.IsolatedAsyncioTestCase):
    def test_preserves_target_settings(self):
        result=layout_for(info(),info(page='target'))
        self.assertEqual(result['pages'][0]['id'],'source')
        self.assertEqual(result['theme'],'target')
        self.assertEqual(result['led']['entity'],'target')

    def test_incompatible_grid(self):
        with self.assertRaises(TransferError):
            layout_for(info(),info(cols=6))

    def test_private_only(self):
        self.assertEqual(device_address({'ip':'192.168.1.10'}),'192.168.1.10')
        for ip in ('127.0.0.1','169.254.169.254','8.8.8.8','example.com'):
            with self.assertRaises(TransferError):
                device_address({'ip':ip})

    def portals(self):
        s,t=AsyncMock(),AsyncMock()
        old=info(page='target')
        new=layout_for(info(),old)
        s.get_json.return_value=info()
        t.get_json.side_effect=[old,{'deck':new}]
        s.icons.return_value=(True,{'test_on.png':40,'test_off.png':40})
        t.icons.return_value=(True,{'test_on.png':40})
        s.read_icon.return_value=b's'*40
        t.read_icon.side_effect=[b't'*40,b's'*40,b's'*40]
        return s,t,old,new

    async def test_copy_icons_before_layout(self):
        s,t,old,new=self.portals()
        result=await transfer(s,t)
        self.assertEqual(result['icons'],2)
        self.assertEqual(result['uploaded'],2)
        t.save.assert_awaited_once_with(new)
        calls=[c[0] for c in t.mock_calls]
        self.assertLess(calls.index('upload'),calls.index('save'))

    async def test_rollback_on_layout_failure(self):
        s,t,old,new=self.portals()
        t.save.side_effect=[TransferError('save failed'),None]
        with self.assertRaisesRegex(TransferError,'restored'):
            await transfer(s,t)
        self.assertEqual(t.save.await_args_list[-1].args,(old['deck'],))
        t.delete.assert_awaited_once_with('test_off.png')
        self.assertEqual(t.upload.await_args_list[-1].args,('test_on.png',b't'*40))

    async def test_reports_progress(self):
        s,t,old,new=self.portals()
        messages=[]
        await transfer(s,t,lambda message,current=0,total=0:messages.append((message,current,total)))
        self.assertEqual(messages[0][0],'Reading source layout')
        self.assertTrue(any('Copying PNG 2 of 2' in m[0] for m in messages))
        self.assertEqual(messages[-1][0],'Verifying destination pages')


class JobTests(unittest.IsolatedAsyncioTestCase):
    async def test_start_returns_before_copy_and_rejects_duplicate(self):
        import asyncio
        import sqlite3
        from aiohttp import web
        from aiohttp.test_utils import TestClient, TestServer
        from unittest.mock import patch
        from layout_copy import install
        db=sqlite3.connect(':memory:')
        db.row_factory=sqlite3.Row
        db.execute('CREATE TABLE secure_keys (id TEXT, state TEXT)')
        db.executemany('INSERT INTO secure_keys VALUES (?,?)',[('a','paired'),('b','paired')])
        devices=[dict(id='a',name='source',ip='192.168.1.10',online=True),
                 dict(id='b',name='target',ip='192.168.1.11',online=True)]
        async def authorize(request):
            return await request.post()
        app=web.Application()
        install(app,authorize,lambda:devices,db)
        started=asyncio.Event()
        release=asyncio.Event()
        async def fake_transfer(source,target,progress):
            progress('Reading icons',1,3)
            started.set()
            await release.wait()
            return dict(pages=2,tiles=5,icons=3,uploaded=3)
        try:
            with patch('layout_copy.transfer',side_effect=fake_transfer):
                async with TestClient(TestServer(app)) as client:
                    payload=dict(source='a',target='b',confirm='yes',source_password='secret')
                    r=await client.post('/api/v1/copy-layout',data=payload)
                    self.assertEqual(r.status,202)
                    job=await r.json()
                    self.assertNotIn('secret',str(job))
                    await asyncio.wait_for(started.wait(),1)
                    r=await client.get('/api/v1/copy-layout')
                    self.assertEqual((await r.json())['message'],'Reading icons')
                    r=await client.post('/api/v1/copy-layout',data=payload)
                    self.assertEqual(r.status,409)
                    self.assertEqual((await r.json())['id'],job['id'])
                    release.set()
                    for _ in range(50):
                        result=await (await client.get('/api/v1/copy-layout')).json()
                        if result['state']=='done':break
                        await asyncio.sleep(.01)
                    self.assertEqual(result['state'],'done')
                    self.assertEqual(result['result']['icons'],3)
        finally:
            db.close()


class LegacyMigrationTests(unittest.IsolatedAsyncioTestCase):
    def test_known_conversions_preserve_placement(self):
        from layout_copy import migrate_legacy_widgets
        tiles=[dict(id='music',type='ha-media',entity='media_player.office',pos={'landscape':{'x':1,'y':2}},tap={'action':'none'}),
               dict(id='heat',type='climate',entity='climate.office',climateLayout='circular',color='#123AbC')]
        deck={'pages':[{'tiles':tiles}]}
        migrate_legacy_widgets(deck,{'legacy_media':False,'legacy_climate':False})
        self.assertEqual(tiles[0]['moduleWidget'],'module:media-player:player')
        self.assertEqual(tiles[0]['moduleSelection'],'media_player.office')
        self.assertEqual(tiles[0]['pos'],{'landscape':{'x':1,'y':2}})
        self.assertNotIn('tap',tiles[0])
        self.assertEqual(tiles[1]['moduleOptions'],{'appearance':'dial','accent':'#123AbC'})
        self.assertNotIn('entity',tiles[1])

    def test_legacy_target_unchanged(self):
        from layout_copy import migrate_legacy_widgets
        tile=dict(type='climate',entity='climate.office')
        migrate_legacy_widgets({'pages':[{'tiles':[tile]}]},{'legacy_climate':True})
        self.assertEqual(tile['type'],'climate')

    async def test_migrated_module_checked_before_writes(self):
        s,t=AsyncMock(),AsyncMock()
        source=info()
        source['deck']['pages'][0]['tiles']=[dict(type='climate',entity='climate.office')]
        target=info(page='target')
        target['legacy_climate']=False
        s.get_json.return_value=source
        t.get_json.side_effect=[target,{'widgets':[]}]
        with self.assertRaisesRegex(TransferError,'module:climate:thermostat'):
            await transfer(s,t)
        t.upload.assert_not_awaited()
        t.save.assert_not_awaited()

    def test_legacy_bambu_detected(self):
        from layout_copy import needs_bambu_migration
        self.assertTrue(needs_bambu_migration({'pages':[{'id':'office_printer','tiles':[]}]},{'bambu_available':False}))

    def test_difference_path(self):
        from layout_copy import difference_path
        self.assertEqual(difference_path([{'tiles':[{'type':'module'}]}],[{'tiles':[{'type':'climate'}]}]),'pages[0].tiles[0].type')


class BambuMigrationTests(unittest.IsolatedAsyncioTestCase):
    def widgets(self):
        return [{'id':'module:bambu:'+k,'module_id':'bambu','setting':{'default':'printer123'}}
                for k in ('hero','ams','slots')]

    def test_preserves_geometry_and_repairs_navigation(self):
        from layout_copy import migrate_legacy_bambu
        tile={'id':'p','type':'bambu','sub':'ams','bambuLook':'classic','bambuAmsUnit':2,
              'pos':{'landscape':{'x':0,'y':1,'w':4,'h':2}}}
        nav={'id':'nav','tap':{'action':'page','page':'office_ams'}}
        deck={'pages':[{'id':'office_ams','tiles':[tile]},
                       {'id':'module_office_ams','tiles':[nav]}],
              'pageReturn':{'returnPage':'office_ams'}}
        migrate_legacy_bambu(deck,self.widgets(),[{'value':'printer123'}])
        self.assertEqual(deck['pages'][0]['id'],'module_office_ams_2')
        self.assertEqual(nav['tap']['page'],'module_office_ams_2')
        self.assertEqual(deck['pageReturn']['returnPage'],'module_office_ams_2')
        self.assertEqual(tile['moduleWidget'],'module:bambu:ams')
        self.assertEqual(tile['moduleSelection'],'printer123')
        self.assertEqual(tile['moduleOptions'],{'appearance':'classic','ams_unit':'2'})
        self.assertEqual(tile['pos']['landscape'],{'x':0,'y':1,'w':4,'h':2})
        self.assertNotIn('sub',tile)

    def test_requires_configured_printer(self):
        from layout_copy import migrate_legacy_bambu
        with self.assertRaisesRegex(TransferError,'default Bambu printer'):
            migrate_legacy_bambu({'pages':[{'id':'office_printer','tiles':[{'type':'bambu'}]}]},self.widgets(),[])

    async def test_missing_bambu_stops_before_writes(self):
        s,t=AsyncMock(),AsyncMock()
        source=info()
        source['deck']['pages'][0]['tiles']=[{'type':'bambu','sub':'hero'}]
        target=info(page='target')
        target['bambu_available']=False
        s.get_json.return_value=source
        t.get_json.side_effect=[target,{'widgets':[]}]
        with self.assertRaisesRegex(TransferError,'Bambu extension'):
            await transfer(s,t)
        t.upload.assert_not_awaited()
        t.save.assert_not_awaited()
