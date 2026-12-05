from utils.utils import step_ok, step_fail


class TestSuite:
    def __init__(self, name):
        self.name = name
        self.tests = []

    def append_test(self, name, func, args=None):
        """
        Add a test to the suite.

        name: Name displayed when the test runs
        func: Function to execute
        args: List/tuple of arguments to pass to func
        """
        if args is None:
            args = []

        self.tests.append((name, func, args))

    def run_suite(self):
        """
        Run all registered tests.
        Returns True if all tests pass, otherwise False.
        """
        result = True

        print(f"=== [TEST] {self.name} ===")

        for name, func, args in self.tests:
            try:
                passed = func(*args)
            except Exception as e:
                passed = False
                print(f"Exception: {e}")

            if passed:
                step_ok(name)
            else:
                step_fail(name)
                result = False

        if result:
            step_ok(f"{self.name} test successful")
        else:
            step_fail(f"{self.name} test failed")

        return result