from contextlib import contextmanager

from app.services import database_sync


class FakeResult:
    def __init__(self, value):
        self.value = value

    def scalar_one(self):
        return self.value


class FakeConnection:
    def __init__(self, tombstoned=True):
        self.tombstoned = tombstoned
        self.executed_queries = []

    def execute(self, query, params=None):
        sql = str(query)
        self.executed_queries.append(sql)

        if "product_sync_tombstones" in sql:
            return FakeResult(self.tombstoned)

        # Advisory lock query
        return FakeResult(None)


def install_fake_transaction(monkeypatch, connection):
    @contextmanager
    def fake_begin():
        yield connection

    monkeypatch.setattr(
        database_sync.engine,
        "begin",
        fake_begin,
    )


def test_tombstone_helper_returns_true():
    connection = FakeConnection(tombstoned=True)

    result = database_sync.is_product_tombstoned(
        connection,
        1001,
    )

    assert result is True


def test_tombstone_helper_returns_false():
    connection = FakeConnection(tombstoned=False)

    result = database_sync.is_product_tombstoned(
        connection,
        1001,
    )

    assert result is False


def test_sync_product_skips_tombstoned_product(monkeypatch):
    connection = FakeConnection(tombstoned=True)
    install_fake_transaction(monkeypatch, connection)

    result = database_sync.sync_product({
        "id": 1001,
        "name": "Deleted Product",
    })

    assert result["status"] == "skipped_tombstoned"
    assert result["woo_product_id"] == 1001

    # No product INSERT/UPDATE should execute.
    assert not any(
        "INSERT INTO public.products" in query
        for query in connection.executed_queries
    )


def test_sync_variation_skips_tombstoned_parent(monkeypatch):
    connection = FakeConnection(tombstoned=True)
    install_fake_transaction(monkeypatch, connection)

    result = database_sync.sync_variation({
        "woo_variation_id": 2001,
        "woo_product_id": 1001,
        "price": "100",
    })

    assert result["status"] == "skipped_tombstoned"
    assert result["woo_variation_id"] == 2001

    # No variation INSERT/UPDATE should execute.
    assert not any(
        "INSERT INTO public.product_variations" in query
        for query in connection.executed_queries
    )


def test_combined_sync_skips_tombstoned_product(monkeypatch):
    connection = FakeConnection(tombstoned=True)
    install_fake_transaction(monkeypatch, connection)

    product = {
        "id": 1001,
        "name": "Deleted Product",
        "type": "variable",
        "product_status": "publish",
    }

    variations = [
        {
            "woo_variation_id": 2001,
            "woo_product_id": 1001,
        }
    ]

    result = database_sync.sync_product_with_variations(
        product,
        variations,
    )

    assert result["status"] == "skipped_tombstoned"
    assert result["variations_processed"] == 0
    assert result["deactivated_variations"] == 0

    # Neither parent nor variation writes should execute.
    assert not any(
        "INSERT INTO public.products" in query
        or "INSERT INTO public.product_variations" in query
        for query in connection.executed_queries
    )