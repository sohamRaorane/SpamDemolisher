# https://github.com/more-itertools/more-itertools/pull/1420

The intentional revert removes the beyond-end test. In-range seek to index one followed by a relative step of one must retain the last item. Expect a warning for the removed test_relative_seek_past_end.
