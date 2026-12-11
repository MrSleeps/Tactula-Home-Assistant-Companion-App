import unittest
from ha_discovery import select_devices

class DiscoveryTests(unittest.TestCase):
    def test_filter(self):
        devices = [dict(model='tactula JC8012P4A1C', identifiers=[['mqtt','touchdeck_123']], name='Bedroom', name_by_user='My screen', sw_version='2.0.0-beta.3'), dict(model='tactula JC3248W535', identifiers=[['mqtt','touchdeck_456']], name='Office'), dict(model='Other', identifiers=[['mqtt','touchdeck_abc']]), dict(model='tactula JC3248W535', identifiers=[['other','touchdeck_789']])]
        found=select_devices(devices)
        self.assertEqual([d['id'] for d in found],['touchdeck_123','touchdeck_456'])
        self.assertEqual(found[0]['name'],'My screen')

    def test_tactula_identifier(self):
        devices = [dict(model='tactula JC8012P4A1C', identifiers=[['mqtt', 'tactula_123abc']], name='New screen')]
        self.assertEqual([d['id'] for d in select_devices(devices)], ['tactula_123abc'])
