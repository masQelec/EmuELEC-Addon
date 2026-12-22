import unittest
from unittest.mock import patch
from gaming_ipc import Lane, Gateway
from gaming_v1 import ProtocolError

PROTOCOL = 'gaming-media-ro/1'

class EditorialTransport(unittest.TestCase):
    def lane(self, enabled):
        lane = Lane('/unused')
        lane.socket = object()
        import time
        lane.last = time.monotonic()
        lane.capabilities = {'features': [],
                             'protocols': {PROTOCOL: ['pin', 'release']} if enabled else {}}
        return lane

    def test_legacy_rejects_before_dispatch(self):
        lane = self.lane(False)
        with patch.object(lane, '_roundtrip') as send:
            with self.assertRaises(ProtocolError):
                lane.request(PROTOCOL, {'operation': 'pin'}, 1)
            send.assert_not_called()

    def test_optional_mutation_is_not_replayed(self):
        lane = self.lane(True)
        with patch.object(lane, '_roundtrip', side_effect=TimeoutError), patch.object(lane, 'close'):
            with self.assertRaises(ProtocolError) as error:
                lane.request(PROTOCOL, {'operation': 'pin'}, 1)
            self.assertEqual(error.exception.code, 'IPC_UNCERTAIN')
            self.assertEqual(lane._roundtrip.call_count, 1)

    def test_requires_both_operations(self):
        lane = self.lane(True)
        lane.capabilities['protocols'][PROTOCOL] = ['pin']
        self.assertFalse(lane.supports(PROTOCOL))

    def test_cloud_rc7_advertises_protocol_without_feature(self):
        lane = self.lane(True)
        self.assertTrue(lane.supports(PROTOCOL))

    def test_pin_and_release_include_native_version(self):
        gateway = Gateway.__new__(Gateway)
        gateway.control = self.lane(True)
        with patch.object(gateway.control, 'request', return_value={'result': 'OK'}) as call:
            gateway.media_ro('pin', session='test', generation='a'*64,
                             boot_id='boot', pid=1, starttime=2)
            self.assertEqual(call.call_args.args[1],
                {'version': PROTOCOL, 'operation': 'pin', 'session': 'test',
                 'generation': 'a'*64, 'boot_id': 'boot', 'pid': 1, 'starttime': 2})
            gateway.media_ro('release', session='test', pin_id='b'*64,
                             boot_id='boot', pid=1, starttime=2)
            self.assertEqual(call.call_args.args[1]['version'], PROTOCOL)
            self.assertEqual(call.call_args.args[1]['operation'], 'release')

