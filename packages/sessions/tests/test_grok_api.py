"""The public interface that adds Grok's reader and test builder."""

from moxi_sessions import api, grok, module, testing


def test_interface_8_adds_grok_and_its_test_builder():
    assert module.INTERFACES == frozenset({2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 19})
    assert api.grok is grok
    assert api.testing.GrokSession is testing.GrokSession
    assert {"grok", "testing"} <= set(api.__all__)
