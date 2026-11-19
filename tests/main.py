from utils.utils import step_debug,step_error,step_fail,step_ok
from tests.test_behavior import TestSuite

def test_classifier():
    from classifier.tests import (
        test_get_host_ip,
        test_check_packets_default_is_host_ip,
    )

    suite = TestSuite("classifier")

    suite.append_test(
        "get_host_ip",
        test_get_host_ip
    )

    suite.append_test(
        "check_packets_default_is_host_ip",
        test_check_packets_default_is_host_ip,
        ["127.0.0.1"]
    )

    return suite.run_suite()

def test_firewall():

    suite = TestSuite("firewall")



    suite.run_suite()

def test_policer():

    suite = TestSuite("policer")



    suite.run_suite()

def test_monitor():

    suite = TestSuite("monitor")



    suite.run_suite()

def run_tests():
    test_classifier()
    test_firewall()
    test_policer()
    test_monitor()