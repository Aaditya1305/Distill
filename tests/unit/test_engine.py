from distill import engine


def test_only_empty_think_wrapper_is_stripped():
    assert engine.THINK.sub("", "<think>\n\n</think>\n\nfix: x") == "fix: x"
    kept = "<think>use a lock</think> here"
    assert engine.THINK.sub("", kept) == kept
