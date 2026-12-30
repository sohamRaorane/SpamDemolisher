import pytest

from specoracle.verify.executable_lines import executable_lines


def test_excludes_comments_blank_lines_and_artificial_line_zero() -> None:
    assert executable_lines("# comment\n\nvalue = 1\n\n# trailing comment\n") == {3}
    assert executable_lines("# only a comment\n") == set()


def test_collects_module_class_method_and_nested_function_without_execution() -> None:
    source = b"""value = 1 / 0
class Example:
    value = 1
    def method(self):
        def inner():
            return self.value
        return inner()
"""
    assert executable_lines(source) == set(range(1, 8))


def test_propagates_syntax_error_with_filename() -> None:
    with pytest.raises(SyntaxError) as error:
        executable_lines(b"def broken(:", "broken.py")
    assert error.value.filename == "broken.py"
