"""The public interface that adds Grok's reader and test builder."""

from moxi_sessions import api, grok, module, testing


def test_interface_8_adds_grok_and_its_test_builder():
    assert 8 in module.INTERFACES
    assert api.grok is grok
    assert api.testing.GrokSession is testing.GrokSession
    assert {"grok", "testing"} <= set(api.__all__)
