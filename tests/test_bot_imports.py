def test_bot_imports() -> None:
    # Sanity check: module graph imports cleanly
    import bot.main  # noqa: F401
