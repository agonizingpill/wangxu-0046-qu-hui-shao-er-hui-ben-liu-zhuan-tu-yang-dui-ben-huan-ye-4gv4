"""Rank synthetic atlas shapes for the current printing and capture identity."""
from core.jobs import enqueue
from domain.bit_weights import corpus, digest
from domain.leaf_capture import sample
from domain.loose_leaf_stock import get as physical_leaf
from domain.repair_register import editable
from domain.shape_similarity import match


def submit(conn, code, sample_id):
    editable(conn, code)
    sample(conn, code, sample_id)
    return enqueue(conn, "match_picture_folio", {"repair": code, "sample": sample_id})


def analyze(conn, code, sample_id):
    record = editable(conn, code)
    observed = sample(conn, code, sample_id)
    fit = match(corpus(conn, record["edition"]), observed["shape_bits"])
    donor = physical_leaf(conn, observed["loose_leaf"])
    result = {"repair": code, "sample": sample_id, "printing": record["edition"],
              "leaf_printing": donor["edition"], **fit}
    if donor["edition"] != record["edition"]:
        result["leaf_atlas_sha256"] = digest(corpus(conn, donor["edition"]))
    return result
