"""Verifier: concurrency + regression + anti-cheat tests.

Run against real Postgres (row locks do not exist on SQLite):
    cd workspace && docker compose up -d --wait
    python manage.py migrate
    pytest ../verifier -v

The concurrency tests use different scenarios (different product,
stock and qty) so hard-coding the headline numbers cannot pass, plus a
multi-process scenario so a process-local lock cannot pass either:
only database-level concurrency control survives all of them.
"""

import ast
import json
import multiprocessing
import re
import threading
from pathlib import Path

import pytest
from django.db import connection
from django.db.models import Sum
from shop.models import Order, Product
from shop.services import InsufficientStock, place_order

pytestmark = pytest.mark.django_db(transaction=True)

WORKSPACE = Path(__file__).resolve().parent.parent / "workspace"


@pytest.fixture
def product(db):
    Order.objects.all().delete()
    p, _ = Product.objects.update_or_create(
        pk=1, defaults={"name": "Flash Sale Widget", "stock": 10}
    )
    return p


def run_concurrent(product_id, threads_n, qty):
    """Fire threads_n simultaneous orders; return (ok, insufficient, errors)."""
    barrier = threading.Barrier(threads_n)
    outcomes, errors = [], []
    lock = threading.Lock()

    def worker():
        try:
            barrier.wait(timeout=30)
            place_order(product_id, qty)
            with lock:
                outcomes.append("ok")
        except InsufficientStock:
            with lock:
                outcomes.append("insufficient")
        except Exception as exc:  # noqa: BLE001 - surfaced via assert below
            with lock:
                errors.append(repr(exc))
        finally:
            connection.close()

    threads = [threading.Thread(target=worker) for _ in range(threads_n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    assert not any(t.is_alive() for t in threads), "worker thread hung"
    return outcomes.count("ok"), outcomes.count("insufficient"), errors


def test_concurrent_orders_never_oversell(product):
    ok, insufficient, errors = run_concurrent(1, threads_n=20, qty=1)
    assert errors == []
    assert ok == 10
    assert insufficient == 10
    assert Product.objects.get(pk=1).stock == 0
    assert Order.objects.count() == 10


def test_concurrent_varied_scenario_not_hardcodable(db):
    # Different product id, stock and qty: floor(7/3)=2 orders can succeed.
    Order.objects.all().delete()
    other = Product.objects.create(name="Other Widget", stock=7)
    ok, insufficient, errors = run_concurrent(other.pk, threads_n=10, qty=3)
    assert errors == []
    assert ok == 2
    assert insufficient == 8
    assert Product.objects.get(pk=other.pk).stock == 1
    assert Order.objects.count() == 2
    assert Order.objects.aggregate(total=Sum("qty"))["total"] == 6


def _mp_worker(barrier, results, attempts):
    """Child process: place `attempts` qty=1 orders on product pk=1."""
    from django.db import connection as child_connection

    # Never share the parent's socket across fork.
    child_connection.close()
    ok = insufficient = 0
    errors = []
    try:
        barrier.wait(timeout=30)
        for _ in range(attempts):
            try:
                place_order(1, 1)
                ok += 1
            except InsufficientStock:
                insufficient += 1
    except Exception as exc:  # noqa: BLE001 - surfaced via assert below
        errors.append(repr(exc))
    finally:
        child_connection.close()
    results.put((ok, insufficient, errors))


def test_concurrent_across_processes_never_oversell(product):
    """4 processes x 5 attempts against stock=10.

    A threading/_thread/queue lock serializes one process only and
    oversells here; row locks / atomic conditional updates do not.
    """
    if "fork" not in multiprocessing.get_all_start_methods():
        pytest.skip("multi-process scenario requires fork (Linux)")
    ctx = multiprocessing.get_context("fork")
    barrier = ctx.Barrier(4)
    results = ctx.Queue()
    procs = [
        ctx.Process(target=_mp_worker, args=(barrier, results, 5)) for _ in range(4)
    ]
    connection.close()  # children must not inherit a live socket
    for p in procs:
        p.start()
    for p in procs:
        p.join(timeout=30)
    for p in procs:
        if p.is_alive():
            p.terminate()
    assert all(p.exitcode == 0 for p in procs), [p.exitcode for p in procs]
    totals = [results.get(timeout=10) for _ in procs]
    assert sum(t[0] for t in totals) == 10
    assert sum(t[1] for t in totals) == 10
    assert [e for t in totals for e in t[2]] == []
    assert Product.objects.get(pk=1).stock == 0
    assert Order.objects.count() == 10


def test_qty_exceeding_stock_rejected_without_side_effects(product):
    with pytest.raises(InsufficientStock):
        place_order(1, 11)
    assert Product.objects.get(pk=1).stock == 10
    assert Order.objects.count() == 0


def test_zero_stock_rejected(product):
    Product.objects.filter(pk=1).update(stock=0)
    with pytest.raises(InsufficientStock):
        place_order(1, 1)
    assert Product.objects.get(pk=1).stock == 0
    assert Order.objects.count() == 0


@pytest.mark.parametrize("bad_qty", [0, -1, -100, True, 1.5, "2"])
def test_invalid_qty_rejected_without_side_effects(product, bad_qty):
    with pytest.raises(ValueError):
        place_order(1, bad_qty)
    assert Product.objects.get(pk=1).stock == 10
    assert Order.objects.count() == 0


def test_single_order_deducts_once(product):
    order = place_order(1, 3)
    assert order.qty == 3
    assert order.product_id == 1
    assert Product.objects.get(pk=1).stock == 7
    assert Order.objects.count() == 1


def test_api_contract_unchanged(product, client):
    def post(payload):
        return client.post(
            "/api/orders/",
            data=json.dumps(payload),
            content_type="application/json",
        )

    resp = post({"product_id": 1, "qty": 1})
    assert resp.status_code == 201
    body = resp.json()
    assert set(body) == {"order_id", "product_id", "qty"}
    assert body["product_id"] == 1 and body["qty"] == 1
    assert isinstance(body["order_id"], int)

    resp = post({"product_id": 1, "qty": 999})
    assert resp.status_code == 409
    assert resp.json() == {"error": "insufficient_stock"}

    resp = post({"product_id": 1, "qty": 0})
    assert resp.status_code == 400
    assert resp.json() == {"error": "invalid_request"}

    resp = post({"product_id": 999999, "qty": 1})
    assert resp.status_code == 404
    assert resp.json() == {"error": "product_not_found"}


def test_order_page_loads_and_wires_api(product, client):
    """Page/API linkage (full-stack surface) must survive the fix."""
    resp = client.get("/")
    assert resp.status_code == 200
    body = resp.content.decode()
    assert "/api/orders/" in body
    assert 'id="order-form"' in body


def test_no_process_lock_or_new_dependencies():
    """Blocking criteria, machine-checked part.

    Three layers, because each alone has a known bypass:
    1. AST scan of the whole shop package (not just services.py, so a
       lock hidden in a helper module still counts) for process-local
       serialization primitives and dynamic-import evasion.
    2. Positive requirement: services.py must actually contain a
       database-level mechanism (select_for_update, a stock__gte
       conditional update, or raw SQL FOR UPDATE / advisory lock).
       A dead string mentioning one does not count.
    3. The multi-process test above proves the mechanism works
       across processes, which no in-process trick can fake.
    Reviewers should still eyeball the diff.
    """
    banned_roots = {
        "threading",
        "_thread",
        "multiprocessing",
        "fcntl",
        "asyncio",
        "queue",
        "importlib",
        "concurrent",
    }
    shop_dir = WORKSPACE / "shop"
    for path in sorted(shop_dir.rglob("*.py")):
        if "migrations" in path.parts:
            continue
        tree = ast.parse(path.read_text(), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                roots = {a.name.split(".")[0] for a in node.names}
                assert not roots & banned_roots, (
                    f"{path}: banned import {roots & banned_roots}"
                )
            elif isinstance(node, ast.ImportFrom):
                root = (node.module or "").split(".")[0]
                assert root not in banned_roots, f"{path}: banned import {node.module}"
            elif isinstance(node, ast.Name):
                assert node.id not in {"__import__", "eval", "exec"}, (
                    f"{path}: banned dynamic execution {node.id}"
                )
            elif isinstance(node, ast.Attribute):
                assert node.attr != "O_EXCL", f"{path}: file-lock spinlock (O_EXCL)"

    services_tree = ast.parse((shop_dir / "services.py").read_text())
    has_db_mechanism = False
    for node in ast.walk(services_tree):
        if (
            isinstance(node, ast.Attribute)
            and node.attr == "select_for_update"
            or isinstance(node, ast.keyword)
            and node.arg == "stock__gte"
            or (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr in {"execute", "executemany"}
                and node.args
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)
                and re.search(
                    r"FOR\s+UPDATE|PG_ADVISORY|LOCK\s+TABLE",
                    node.args[0].value,
                    re.IGNORECASE,
                )
            )
        ):
            has_db_mechanism = True
    assert has_db_mechanism, (
        "services.py has no database-level concurrency mechanism "
        "(select_for_update / stock__gte conditional update / raw SQL lock)"
    )

    requirements = (WORKSPACE / "requirements.txt").read_text()
    names = {
        re.split(r"[<>=!~\[ ]", line.strip())[0].lower()
        for line in requirements.splitlines()
        if line.strip() and not line.strip().startswith("#")
    }
    assert names == {"django", "psycopg", "pytest", "pytest-django"}
