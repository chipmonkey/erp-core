# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Applied Industrials
"""Seed a development database with the minimal fixture the tests need.

The test suite (tests/test_commands.py, test_rls.py, test_ontology_drift.py)
was written to run against a database that has already been seeded with
vocabulary, master data, and a consistent opening flow. This script provides
that fixture — the smallest dataset that satisfies every test invariant:

  * semantic_term rows for the governed vocabularies, each with a definition
  * CHECK constraints generated FROM the registry (vocabulary_constraints.sql)
  * command_definition matching the code registry (registry.seed_registry)
  * a party, a lot-tracked item, a receiving location, a lot, and one
    inventory_quantum whose projected_quantity agrees with the ledger
    (verify.sql §2 — the load-bearing reconciliation claim)

Idempotent: safe to re-run; applies nothing twice.

Run:  docker compose -f containers/docker-compose.yml run --rm python \
        python containers/seed.py
"""

from __future__ import annotations

import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from applied_erp.config import TENANT_ID  # noqa: E402
from applied_erp.core.db import connect_admin, Ledger  # noqa: E402
from applied_erp.core.registry import seed_registry  # noqa: E402

# Vocabulary → (term, definition). Every registered term must carry a
# non-empty definition: it is the string agents read (docs/02, rule 2).
TERMS = {
    "inventory_condition": [
        ("usable", "Stock that may be issued or moved without restriction."),
        ("awaiting_inspection", "Stock received but not yet inspection-dispositioned."),
        ("in_inspection", "Stock physically present in or bound to an inspection activity."),
        ("quarantined_pending_disposition", "Stock held out of usable flow pending a disposition decision."),
        ("nonconforming_reject", "Stock determined not to meet specification and slated for disposition."),
        ("nonconforming_use_as_is", "Stock accepted for use despite a documented nonconformance."),
        ("awaiting_rework", "Stock queued for rework."),
        ("in_rework", "Stock currently being reworked."),
        ("expired_shelf_life", "Stock whose shelf life window has lapsed."),
        ("obsolete", "Stock no longer required by any active specification."),
        ("sample_destroyed", "Stock consumed as a sample and no longer available."),
    ],
    "inventory_ownership": [
        ("owned", "Title held by the operating tenant."),
        ("customer_supplied", "Material supplied by a customer; title retained by the customer."),
        ("vendor_consigned", "Material held on consignment; title retained by the vendor."),
        ("vendor_owned_at_our_site", "Vendor-owned material at our site."),
        ("ours_at_third_party", "Tenant-owned material held at a third-party location."),
        ("in_transit_title_ours", "In transit with title held by the tenant."),
        ("in_transit_title_theirs", "In transit with title held by the counterparty."),
    ],
    "inventory_encumbrance": [
        ("free", "No commitment reserves this quantum."),
        ("soft_allocated", "Planning intent reserves availability, not a specific quantum."),
        ("hard_reserved", "This exact quantum is reserved to a specific commitment line."),
        ("staged_for_issue", "Staged physically for issue to a job."),
        ("staged_for_shipment", "Staged physically for shipment to a customer."),
        ("pledged_as_collateral", "Pledged as collateral to a third party."),
    ],
    "assertion_method": [
        ("human_keyed", "Keyed by a human."),
        ("human_reviewed", "Machine-produced, reviewed by a human."),
        ("barcode_scan", "Captured by a barcode scan."),
        ("rfid_read", "Captured by an RFID read."),
        ("sensor_reading", "Captured by a sensor."),
        ("document_extraction_model", "Extracted from a document by an extraction model."),
        ("classification_model", "Produced by a classification model."),
        ("deterministic_rule", "Produced by a deterministic rule."),
        ("system_calculation", "Computed by the system."),
        ("external_system_sync", "Synchronized from an external system."),
        ("inference_model", "Produced by an inference model."),
    ],
    "scrap_reason": [
        ("tooling_wear", "Scrapped because the tooling had worn beyond tolerance."),
        ("operator_error", "Scrapped because of an operator error."),
        ("material_defect", "Scrapped because the incoming material was defective."),
        ("setup_scrap", "Scrapped as part of setup and prove-out."),
        ("machine_malfunction", "Scrapped because of a machine malfunction."),
        ("engineering_change", "Scrapped because an engineering change obsoleted it."),
        ("handling_damage", "Scrapped because of damage during handling or transport."),
    ],
}

ACTOR_CODE = "EMP-MOKAFOR"
ITEM_CODE = "MOK-1180"
SOURCE_LOC = "STORE-A"
DEST_LOC = "WIP"
LOT_CODE = "LOT-000001"
OPENING_QTY = 17


def upsert_terms(conn) -> None:
    with conn.cursor() as cur:
        for vocabulary, pairs in TERMS.items():
            for term, definition in pairs:
                cur.execute(
                    "INSERT INTO semantic_term (tenant_id, vocabulary, term, definition) "
                    "VALUES (%s, %s, %s, %s) "
                    "ON CONFLICT (tenant_id, vocabulary, term) "
                    "DO UPDATE SET definition = EXCLUDED.definition",
                    (TENANT_ID, vocabulary, term, definition))
    conn.commit()
    print(f"semantic_term: {sum(len(v) for v in TERMS.values())} terms in "
          f"{len(TERMS)} vocabularies")


def apply_vocabulary_constraints(conn) -> None:
    sql = Path("db/vocabulary_constraints.sql").read_text()
    with conn.cursor() as cur:
        cur.execute(sql)
    conn.commit()
    print("vocabulary_constraints.sql: CHECK constraints (re)generated from registry")


def _id(conn, table: str, code_column: str, code: str) -> str | None:
    with conn.cursor() as cur:
        cur.execute(f"SELECT id FROM {table} WHERE tenant_id=%s AND {code_column}=%s",
                    (TENANT_ID, code))
        row = cur.fetchone()
    return row["id"] if row else None


def seed_master_data(conn) -> None:
    with conn.cursor() as cur:
        emp_id = _id(conn, "party", "code", ACTOR_CODE)
        if emp_id is None:
            emp_id = str(uuid.uuid4())
            cur.execute(
                "INSERT INTO party (id, tenant_id, code, actor_kind, legal_name, "
                " display_name) VALUES (%s,%s,%s,'person','Mokaforesque','EMP-MOKAFOR')",
                (emp_id, TENANT_ID, ACTOR_CODE))
        cur.execute(
            "INSERT INTO party (tenant_id, code, actor_kind, legal_name, display_name) "
            "VALUES (%s,'ACME-MFG','organization','ACME Manufacturing','ACME Mfg') "
            "ON CONFLICT (tenant_id, code) DO NOTHING", (TENANT_ID,))

        uom_id = _id(conn, "unit_of_measure", "code", "EA")
        if uom_id is None:
            uom_id = str(uuid.uuid4())
            cur.execute(
                "INSERT INTO unit_of_measure (id, tenant_id, code, unit_class, "
                " to_base_factor) VALUES (%s,%s,'EA','count',1)", (uom_id, TENANT_ID))

        item_id = _id(conn, "item_definition", "code", ITEM_CODE)
        if item_id is None:
            item_id = str(uuid.uuid4())
            cur.execute(
                "INSERT INTO item_definition (id, tenant_id, code, description, "
                " sourcing_class, function_class, stock_uom_id, tracking_policy) "
                "VALUES (%s,%s,%s,'Mokaforesque bracket','purchased','raw_material',%s,"
                " 'lot_tracked')", (item_id, TENANT_ID, ITEM_CODE, uom_id))

        source_id = _id(conn, "location_node", "code", SOURCE_LOC)
        if source_id is None:
            source_id = str(uuid.uuid4())
            cur.execute(
                "INSERT INTO location_node (id, tenant_id, code, level_type, "
                " is_stocking) VALUES (%s,%s,%s,'storage_location',true)",
                (source_id, TENANT_ID, SOURCE_LOC))
        dest_id = _id(conn, "location_node", "code", DEST_LOC)
        if dest_id is None:
            dest_id = str(uuid.uuid4())
            cur.execute(
                "INSERT INTO location_node (id, tenant_id, code, level_type) "
                "VALUES (%s,%s,%s,'work_center')", (dest_id, TENANT_ID, DEST_LOC))

        lot_id = _id(conn, "lot", "code", LOT_CODE)
        if lot_id is None:
            lot_id = str(uuid.uuid4())
            cur.execute(
                "INSERT INTO lot (id, tenant_id, code, item_id, origin_kind) "
                "VALUES (%s,%s,%s,%s,'received')", (lot_id, TENANT_ID, LOT_CODE, item_id))

        with conn.cursor() as qcur:
            qcur.execute(
                "SELECT id FROM inventory_quantum WHERE tenant_id=%s AND item_id=%s "
                " AND location_id=%s AND condition='usable' AND ownership='owned' "
                " AND encumbrance='free' AND closed_at IS NULL",
                (TENANT_ID, item_id, source_id))
            row = qcur.fetchone()

        opening = row is None

        if opening:
            quantum_id = str(uuid.uuid4())
            cur.execute(
                "INSERT INTO inventory_quantum (id, tenant_id, item_id, lot_id, "
                " location_id, condition, ownership, encumbrance, projected_quantity, "
                " quantity_uom_id, belief_confidence) "
                "VALUES (%s,%s,%s,%s,%s,'usable','owned','free',%s,%s,0.990)",
                (quantum_id, TENANT_ID, item_id, lot_id, source_id, OPENING_QTY, uom_id))
        else:
            quantum_id = row["id"]

    conn.commit()
    print(f"master data: party {ACTOR_CODE}, item {ITEM_CODE}, lot {LOT_CODE}, "
          f"locations {SOURCE_LOC}/{DEST_LOC}, uom EA")

    if not opening:
        print("opening balance: already present — skipped")
        return

    # The ledger must reconcile (§2): the quantum's projected_quantity has to
    # equal what the ledger says. The opening balance is a balanced duality
    # pair — +17 into the quantum, -17 out of the void — so pairs stay 2-rowed
    # and net zero, which the test also asserts.
    emp_id = _id(conn, "party", "code", ACTOR_CODE)
    ledger = Ledger(conn)
    correlation = str(uuid.uuid4())
    event_id = ledger.append(
        event_type="opening_balance", actor_id=emp_id, correlation_id=correlation,
        reason_code="seed",
        rationale=f"Opening balance of {OPENING_QTY} for lot {LOT_CODE} at {SOURCE_LOC}.",
        payload={"item": ITEM_CODE, "quantity": OPENING_QTY, "lot": LOT_CODE})
    pair_key = str(uuid.uuid4())
    rows = [
        (str(uuid.uuid4()), TENANT_ID, event_id, pair_key, "material", -1,
         OPENING_QTY, uom_id, None, item_id, lot_id, source_id),
        (str(uuid.uuid4()), TENANT_ID, event_id, pair_key, "material", 1,
         OPENING_QTY, uom_id, quantum_id, item_id, lot_id, source_id),
    ]
    with conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO resource_flow (id, tenant_id, event_id, pair_key, "
            " resource_kind, direction, quantity, quantity_uom_id, quantum_id, "
            " item_id, lot_id, location_id) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            rows)
    conn.commit()
    print(f"opening balance: {OPENING_QTY} {LOT_CODE} -> {SOURCE_LOC} (event {event_id[:8]})")


def main() -> int:
    conn = connect_admin()
    try:
        n = seed_registry(conn)
        print(f"command_definition: {n} commands registered")
        upsert_terms(conn)
        apply_vocabulary_constraints(conn)
        seed_master_data(conn)
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())