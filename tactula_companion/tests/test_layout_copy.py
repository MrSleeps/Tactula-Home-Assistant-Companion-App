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
