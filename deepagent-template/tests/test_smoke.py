import os

os.environ.setdefault("GOOGLE_API_KEY", "dummy")


def test_graph_builds():
    from agent_app.agent import graph

    assert graph is not None


def test_word_count():
    from agent_app.tools import word_count

    assert word_count.invoke({"text": "ala ma kota"}) == 3
