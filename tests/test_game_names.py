from pequeno_principe.infra.game_names import CommunityDragonNames


async def test_names_are_downloaded_once_and_reused_from_disk(tmp_path):
    class Response:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        def raise_for_status(self):
            pass

        async def json(self):
            return {"setData": [{"traits": [{"apiName": "TFT_Trait", "name": "Feiticeiro"}]}]}

    class Session:
        calls = 0

        def get(self, *args, **kwargs):
            self.calls += 1
            return Response()

    session = Session()
    resolver = CommunityDragonNames(tmp_path, session=session)
    assert await resolver.resolve("trait", "TFT_Trait") == "Feiticeiro"
    assert await resolver.resolve("unit", "unknown_unit") == "unknown unit"
    assert session.calls == 1
    assert (
        await CommunityDragonNames(tmp_path, session=session).resolve("trait", "TFT_Trait")
        == "Feiticeiro"
    )
    assert session.calls == 1


async def test_champion_names_cached_and_fallback(tmp_path):
    class Response:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        def raise_for_status(self):
            pass

        async def json(self):
            return [{"id": 62, "alias": "MonkeyKing", "name": "Wukong"}]

    session = type("Session", (), {"get": lambda self, *a, **kw: Response()})()
    resolver = CommunityDragonNames(tmp_path, session=session)
    assert await resolver.resolve("champion", "62") == "Wukong"
    assert await resolver.resolve("champion", "MonkeyKing") == "Wukong"
    assert await resolver.resolve("champion", "999") == "999"
    assert await CommunityDragonNames(tmp_path).resolve("champion", "62") == "Wukong"
