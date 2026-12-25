import csv
import json
import re
from datetime import date
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Customer, CustomerReply, Invoice, PlaybookStep

BACKEND_DIR = Path(__file__).resolve().parents[1]
PROJECT_DIR = BACKEND_DIR.parent


def _read_sample_replies(path: Path) -> list[tuple[str, str]]:
    source = path.read_text(encoding="utf-8")
    pattern = re.compile(
        r"\*\*.*?,\s*((?:INV-\d+)(?:\s*,\s*INV-\d+)*)\*\*\s*\n\s*>\s*(.*?)(?=\n\s*\n\d+\.|\Z)",
        re.DOTALL,
    )
    records: list[tuple[str, str]] = []
    for match in pattern.finditer(source):
        invoice_numbers = re.findall(r"INV-\d+", match.group(1))
        reply_text = re.sub(r"\s*\n\s*>\s*", " ", match.group(2)).strip()
        for invoice_no in invoice_numbers:
            records.append((invoice_no, reply_text))
    return records


def seed_database(session: Session) -> dict[str, int]:
    invoice_path = PROJECT_DIR / "invoices.csv"
    playbook_path = PROJECT_DIR / "playbook.json"
    replies_path = PROJECT_DIR / "sample_replies.md"
    required_files = (invoice_path, playbook_path, replies_path)
    missing = [str(path) for path in required_files if not path.exists()]
    if missing:
        raise FileNotFoundError(
            f"Required seed input file(s) missing: {', '.join(missing)}"
        )

    counts = {"customers": 0, "invoices": 0, "playbook_steps": 0, "sample_replies": 0}

    # Read existing keys once to avoid one database round-trip per CSV row.
    customers_by_name = {
        customer.name: customer for customer in session.scalars(select(Customer)).all()
    }
    invoices_by_no = {
        invoice.invoice_no: invoice
        for invoice in session.scalars(select(Invoice)).all()
    }
    existing_steps = set(session.scalars(select(PlaybookStep.step_number)).all())
    existing_reply_keys = set(
        session.execute(
            select(Invoice.invoice_no, CustomerReply.reply_text)
            .join(CustomerReply, CustomerReply.invoice_id == Invoice.id)
            .where(CustomerReply.source == "sample")
        ).all()
    )

    with invoice_path.open("r", encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            customer = customers_by_name.get(row["customer"])
            if customer is None:
                customer = Customer(
                    name=row["customer"],
                    contact_name=row["contact_name"],
                    contact_email=row["contact_email"],
                )
                session.add(customer)
                customers_by_name[row["customer"]] = customer
                counts["customers"] += 1

            if row["invoice_no"] not in invoices_by_no:
                invoice = Invoice(
                    customer=customer,
                    invoice_no=row["invoice_no"],
                    invoice_date=date.fromisoformat(row["invoice_date"]),
                    due_date=date.fromisoformat(row["due_date"]),
                    amount_inr=row["amount_inr"],
                    status="overdue",
                )
                session.add(invoice)
                invoices_by_no[row["invoice_no"]] = invoice
                counts["invoices"] += 1

    # Flush once so newly-created invoice IDs are available for reply links.
    session.flush()

    playbook = json.loads(playbook_path.read_text(encoding="utf-8"))
    for item in playbook["steps"]:
        if item["step"] not in existing_steps:
            session.add(
                PlaybookStep(
                    step_number=item["step"],
                    name=item["name"],
                    day_offset=item["day"],
                    subject_template=item["subject"],
                    body_template=item["body"],
                )
            )
            counts["playbook_steps"] += 1

    for invoice_no, reply_text in _read_sample_replies(replies_path):
        invoice = invoices_by_no.get(invoice_no)
        if invoice is None:
            continue
        reply_key = (invoice_no, reply_text)
        if reply_key not in existing_reply_keys:
            session.add(
                CustomerReply(
                    invoice_id=invoice.id,
                    reply_text=reply_text,
                    source="sample",
                )
            )
            existing_reply_keys.add(reply_key)
            counts["sample_replies"] += 1

    session.commit()
    return counts
