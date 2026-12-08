"""End-to-end checks for cross-printing substitution in the binding release flow."""
import pytest
from fastapi.testclient import TestClient

from core.queue_worker import perform_one
from main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as api:
        yield api


@pytest.fixture(scope="module")
def operator(client):
    return token(client, "operator", "operator-wangxu-demo")


@pytest.fixture(scope="module")
def admin(client):
    return token(client, "admin", "admin-wangxu-demo")


def token(client, username, password):
    reply = client.post("/auth/login", json={"username": username, "password": password})
    assert reply.status_code == 200, reply.text
    return {"Authorization": f"Bearer {reply.json()['access_token']}"}


def drain():
    while perform_one():
        pass


def masters(client, auth, printing):
    reply = client.get(f"/picture-editions/{printing}", headers=auth)
    assert reply.status_code == 200, reply.text
    return {row["leaf_no"]: row for row in reply.json()["atlas"]}


def flip(bits, index):
    return bits[:index] + str(1 - int(bits[index])) + bits[index + 1:]


def register_leaf(client, auth, code, printing):
    reply = client.post("/loose-leaves", json={"code": code, "edition": printing,
                                               "origin": "donor", "origin_ref": f"SHELF-{code}"}, headers=auth)
    assert reply.status_code == 201, reply.text


def open_and_capture(client, auth, repair, leaf_code, bits):
    reply = client.post("/binding-repairs", json=repair, headers=auth)
    assert reply.status_code == 201, reply.text
    scan = client.post(f"/binding-repairs/{repair['code']}/samples",
                       json={"loose_leaf": leaf_code, "scan_ref": f"SCAN-{repair['code']}",
                             "shape_bits": bits}, headers=auth)
    assert scan.status_code == 201, scan.text
    return scan.json()["id"]


def match_job(client, auth, code, sample_id):
    reply = client.post(f"/binding-repairs/{code}/matching", json={"sample_id": sample_id}, headers=auth)
    assert reply.status_code == 202, reply.text
    drain()
    job = client.get(f"/jobs/{reply.json()['id']}", headers=auth).json()
    assert job["status"] == "succeeded", job
    return job


def orient(client, auth, code, sample_id, side):
    reply = client.post(f"/binding-repairs/{code}/orientation",
                        json={"sample_id": sample_id, "checked_side": side, "title_upright": True,
                              "guide_ref": f"GUIDE-{code}"}, headers=auth)
    assert reply.status_code == 201, reply.text
    return reply.json()["id"]


def release(client, auth, code, job_id, check_id):
    return client.post(f"/binding-repairs/{code}/release",
                       json={"job_id": job_id, "orientation_check": check_id}, headers=auth)


def test_identical_page_may_substitute_across_printings(client, operator, admin):
    p1, p2 = masters(client, operator, "WIND-P1"), masters(client, operator, "WIND-P2")
    assert p1[2]["shape_bits"] == p2[2]["shape_bits"]
    register_leaf(client, operator, "LEAF-XP-2", "WIND-P2")
    sample_id = open_and_capture(client, operator,
                                 {"code": "RP-XP-2", "copy_code": "WIND-BAG-04", "leaf_no": 2,
                                  "fault": "missing"}, "LEAF-XP-2", p2[2]["shape_bits"])
    job = match_job(client, operator, "RP-XP-2", sample_id)
    assert job["result"]["printing"] == "WIND-P1"
    assert job["result"]["leaf_printing"] == "WIND-P2"
    assert job["result"]["leaf_atlas_sha256"]
    check = orient(client, operator, "RP-XP-2", sample_id, p1[2]["binding_side"])
    reply = release(client, admin, "RP-XP-2", job["id"], check)
    assert reply.status_code == 201, reply.text
    assert reply.json()["copy_edition"] == "WIND-P1"
    assert reply.json()["leaf_edition"] == "WIND-P2"
    readback = client.get("/binding-repairs/RP-XP-2", headers=operator).json()
    assert readback["repair"]["edition"] == "WIND-P1"
    assert readback["release"]["copy_edition"] == "WIND-P1"
    assert readback["release"]["leaf_edition"] == "WIND-P2"
    assert readback["release"]["loose_leaf"] == "LEAF-XP-2"


def test_near_page_stays_missing(client, operator, admin):
    p1, p2 = masters(client, operator, "WIND-P1"), masters(client, operator, "WIND-P2")
    assert p1[3]["shape_bits"] != p2[3]["shape_bits"]
    register_leaf(client, operator, "LEAF-XN-3", "WIND-P2")
    sample_id = open_and_capture(client, operator,
                                 {"code": "RP-XN-3", "copy_code": "WIND-BAG-04", "leaf_no": 3,
                                  "fault": "missing"}, "LEAF-XN-3", p2[3]["shape_bits"])
    job = match_job(client, operator, "RP-XN-3", sample_id)
    assert job["result"]["clear_match"]
    check = orient(client, operator, "RP-XN-3", sample_id, p1[3]["binding_side"])
    reply = release(client, admin, "RP-XN-3", job["id"], check)
    assert reply.status_code == 409
    assert "stays empty" in reply.json()["detail"]
    readback = client.get("/binding-repairs/RP-XN-3", headers=operator).json()
    assert readback["release"] is None


def test_late_replicate_on_leaf_printing_blocks_release(client, operator, admin):
    p1, p2 = masters(client, operator, "WIND-P1"), masters(client, operator, "WIND-P2")
    register_leaf(client, operator, "LEAF-XL-2", "WIND-P2")
    sample_id = open_and_capture(client, operator,
                                 {"code": "RP-XL-2", "copy_code": "WIND-BAG-04", "leaf_no": 2,
                                  "fault": "missing"}, "LEAF-XL-2", p2[2]["shape_bits"])
    job = match_job(client, operator, "RP-XL-2", sample_id)
    check = orient(client, operator, "RP-XL-2", sample_id, p1[2]["binding_side"])
    late = client.post("/picture-editions/WIND-P2/atlas/2/replicates",
                       json={"sample_ref": "WIND-P2-2-LATE", "shape_bits": flip(p2[2]["shape_bits"], 5)},
                       headers=admin)
    assert late.status_code == 201, late.text
    stale = release(client, admin, "RP-XL-2", job["id"], check)
    assert stale.status_code == 409
    assert "repeat the shape comparison" in stale.json()["detail"]
    retry = match_job(client, operator, "RP-XL-2", sample_id)
    reply = release(client, admin, "RP-XL-2", retry["id"], check)
    assert reply.status_code == 201, reply.text
    assert reply.json()["loose_leaf"] == "LEAF-XL-2"
    assert reply.json()["leaf_edition"] == "WIND-P2"


def test_late_replicate_on_copy_printing_blocks_release(client, operator, admin):
    p1 = masters(client, operator, "WIND-P1")
    register_leaf(client, operator, "LEAF-XC-4", "WIND-P1")
    sample_id = open_and_capture(client, operator,
                                 {"code": "RP-XC-4", "copy_code": "WIND-BAG-04", "leaf_no": 4,
                                  "fault": "missing"}, "LEAF-XC-4", p1[4]["shape_bits"])
    job = match_job(client, operator, "RP-XC-4", sample_id)
    assert "leaf_atlas_sha256" not in job["result"]
    check = orient(client, operator, "RP-XC-4", sample_id, p1[4]["binding_side"])
    late = client.post("/picture-editions/WIND-P1/atlas/4/replicates",
                       json={"sample_ref": "WIND-P1-4-LATE", "shape_bits": flip(p1[4]["shape_bits"], 7)},
                       headers=admin)
    assert late.status_code == 201, late.text
    stale = release(client, admin, "RP-XC-4", job["id"], check)
    assert stale.status_code == 409
    assert "repeat the shape comparison" in stale.json()["detail"]
    retry = match_job(client, operator, "RP-XC-4", sample_id)
    reply = release(client, admin, "RP-XC-4", retry["id"], check)
    assert reply.status_code == 201, reply.text
    assert reply.json()["loose_leaf"] == "LEAF-XC-4"
    assert reply.json()["copy_edition"] == reply.json()["leaf_edition"] == "WIND-P1"


def test_same_printing_flow_unchanged(client, operator, admin):
    p1 = masters(client, operator, "WIND-P1")
    register_leaf(client, operator, "LEAF-XB-5", "WIND-P1")
    sample_id = open_and_capture(client, operator,
                                 {"code": "RP-XB-5", "copy_code": "WIND-BAG-04", "leaf_no": 5,
                                  "fault": "missing"}, "LEAF-XB-5", p1[5]["shape_bits"])
    job = match_job(client, operator, "RP-XB-5", sample_id)
    assert job["result"]["leaf_printing"] == "WIND-P1"
    check = orient(client, operator, "RP-XB-5", sample_id, p1[5]["binding_side"])
    reply = release(client, admin, "RP-XB-5", job["id"], check)
    assert reply.status_code == 201, reply.text
    assert reply.json()["copy_edition"] == reply.json()["leaf_edition"] == "WIND-P1"


def test_workshop_policy_still_enforced(client, operator, admin):
    p1 = masters(client, operator, "WIND-P1")
    sample_id = open_and_capture(client, operator,
                                 {"code": "RP-WS-6", "copy_code": "WIND-BAG-04", "leaf_no": 6,
                                  "fault": "missing"}, "LEAF-REPRO-2", p1[6]["shape_bits"])
    job = match_job(client, operator, "RP-WS-6", sample_id)
    check = orient(client, operator, "RP-WS-6", sample_id, p1[6]["binding_side"])
    reply = release(client, admin, "RP-WS-6", job["id"], check)
    assert reply.status_code == 409
    assert "does not authorize a workshop-reproduced leaf" in reply.json()["detail"]


def test_consumed_leaf_cannot_be_spent_twice(client, operator, admin):
    p1 = masters(client, operator, "WIND-P1")
    register_leaf(client, operator, "LEAF-XU-5", "WIND-P1")
    first = open_and_capture(client, operator,
                             {"code": "RP-XU-5", "copy_code": "WIND-BAG-04", "leaf_no": 5,
                              "fault": "missing"}, "LEAF-XU-5", p1[5]["shape_bits"])
    job = match_job(client, operator, "RP-XU-5", first)
    check = orient(client, operator, "RP-XU-5", first, p1[5]["binding_side"])
    reply = release(client, admin, "RP-XU-5", job["id"], check)
    assert reply.status_code == 201, reply.text
    second = open_and_capture(client, operator,
                              {"code": "RP-XU-1", "copy_code": "WIND-BAG-04", "leaf_no": 1,
                               "fault": "missing"}, "LEAF-XU-5", p1[1]["shape_bits"])
    job = match_job(client, operator, "RP-XU-1", second)
    check = orient(client, operator, "RP-XU-1", second, p1[1]["binding_side"])
    reply = release(client, admin, "RP-XU-1", job["id"], check)
    assert reply.status_code == 409
    readback = client.get("/binding-repairs/RP-XU-1", headers=operator).json()
    assert readback["release"] is None
