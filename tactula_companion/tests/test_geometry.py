import unittest
from secure_pairing import proof, verified_display, verified_runtime

class GeometryTests(unittest.TestCase):
    def test_signed_geometry(self):
        key = bytes(range(32)); nonce = 'a'*32
        d = {'width':1280,'height':800,'rotation':3,'proof':proof(key,f'display:{nonce}:1280:800:3')}
        self.assertEqual(verified_display(key,nonce,{'display':d}),{'width':1280,'height':800,'rotation':3})
        self.assertIsNone(verified_display(key,'b'*32,{'display':d}))
        self.assertIsNone(verified_display(key,nonce,{'display':dict(d,width=800)}))
        self.assertIsNone(verified_display(key,nonce,{}))
        self.assertIsNone(verified_display(key,nonce,{'display':dict(d,rotation=True)}))

    def test_runtime(self):
        key=bytes(range(32)); nonce='a'*32
        r={'firmware':'2.0.0-beta.4','ip':'192.168.1.10'}
        body={'runtime':dict(r,proof=proof(key,f'runtime:{nonce}:2.0.0-beta.4:192.168.1.10'))}
        self.assertEqual(verified_runtime(key,nonce,body),r)
        self.assertIsNone(verified_runtime(key,'b'*32,body))
        self.assertIsNone(verified_runtime(key,nonce,{'runtime':dict(body['runtime'],ip='192.168.1.11')}))
        self.assertIsNone(verified_runtime(key,nonce,{}))
