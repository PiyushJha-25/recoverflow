from datetime import date, timedelta
from decimal import Decimal
from secrets import token_urlsafe
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import or_, select
from sqlalchemy.orm.exc import StaleDataError

from database import Session
from models import Claim

Status = Literal["Draft", "Ready", "Sent", "Acknowledged", "Disputed", "Recovered"]
Eligibility = Literal["Eligible", "Ineligible", "Needs review"]
Action = Literal["ready", "share", "recover"]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)]
Reference = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=250)]
Evidence = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=6000)]
Money = Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2)]


class ClaimInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_name: ShortText
    project_name: ShortText
    expense_title: ShortText
    merchant: ShortText
    amount: Money
    currency: Literal["INR"] = "INR"
    category: ShortText
    expense_date: date
    contract_clause: Reference
    contract_excerpt: Evidence
    justification: Evidence
    receipt_reference: Reference
    eligibility: Eligibility
    due_date: date | None = None


class ResponseInput(BaseModel):
    decision: Literal["Acknowledged", "Disputed"]
    comment: Annotated[str, StringConstraints(strip_whitespace=True, max_length=3000)] = ""


class ClaimError(Exception):
    def __init__(self, status_code, message):
        self.status_code = status_code
        super().__init__(message)


def serialize(claim, include_share=False):
    data = ClaimInput.model_validate(claim, from_attributes=True).model_dump(mode="json")
    data.update(id=claim.id, status=claim.status, source=claim.source,
                created_at=claim.created_at.isoformat(), updated_at=claim.updated_at.isoformat(),
                response_decision=claim.response_decision, response_comment=claim.response_comment)
    if include_share:
        data["share_path"] = f"/claim/{claim.share_token}" if claim.share_token else None
    return data


def save(session):
    try:
        session.commit()
    except StaleDataError as exc:
        raise ClaimError(409, "This claim changed. Refresh and try again.") from exc


def create_claim(details, source="Manual"):
    with Session() as session:
        claim = Claim(**details.model_dump(), id=str(uuid4()), status="Draft", source=source)
        session.add(claim)
        save(session)
        return serialize(claim)


def lookup(session, claim_id):
    claim = session.get(Claim, claim_id)
    if claim is None:
        raise ClaimError(404, "Claim not found.")
    return claim


def get_claim(claim_id, include_share=False):
    with Session() as session:
        return serialize(lookup(session, claim_id), include_share)


def list_claims(search="", status=None, limit=100, offset=0, include_share=False):
    query = select(Claim)
    if search.strip():
        value = search.strip()
        query = query.where(or_(*(column.icontains(value, autoescape=True) for column in (
            Claim.client_name, Claim.project_name, Claim.expense_title, Claim.merchant, Claim.id
        ))))
    if status:
        query = query.where(Claim.status == status)
    query = query.order_by(Claim.created_at.desc(), Claim.id).offset(offset).limit(limit)
    with Session() as session:
        return [serialize(claim, include_share) for claim in session.scalars(query)]


def edit_claim(claim_id, details):
    with Session() as session:
        claim = lookup(session, claim_id)
        if claim.status == "Recovered":
            raise ClaimError(409, "Recovered claims are locked to preserve payment history.")
        changes = details.model_dump()
        if any(getattr(claim, field) != value for field, value in changes.items()):
            for field, value in changes.items():
                setattr(claim, field, value)
            claim.status = "Draft"
            claim.share_token = None
            claim.response_comment = None
            claim.response_decision = None
            save(session)
        return serialize(claim, True)


def change_status(claim_id, action):
    with Session() as session:
        claim = lookup(session, claim_id)
        if action == "ready" and claim.status == "Draft" and claim.eligibility == "Eligible":
            claim.status = "Ready"
        elif action == "share" and claim.status == "Ready":
            claim.share_token = token_urlsafe(32)
            claim.status = "Sent"
        elif action == "share" and claim.share_token:
            return serialize(claim, True)
        elif action == "recover" and claim.status in {"Sent", "Acknowledged", "Disputed"}:
            claim.status = "Recovered"
        else:
            raise ClaimError(409, "This action is unavailable for the claim’s status or eligibility.")
        save(session)
        return serialize(claim, True)


def shared_claim(token, response=None):
    with Session() as session:
        claim = session.scalar(select(Claim).where(Claim.share_token == token))
        if claim is None:
            raise ClaimError(404, "This claim link is unavailable.")
        if response:
            if claim.status != "Sent":
                raise ClaimError(409, "This claim no longer accepts a response.")
            claim.status = response.decision
            claim.response_decision = response.decision
            claim.response_comment = response.comment
            save(session)
        data = serialize(claim)
        for internal in ("eligibility", "source", "created_at", "updated_at", "receipt_reference"):
            data.pop(internal)
        return data


def summary():
    with Session() as session:
        rows = session.execute(select(Claim.client_name, Claim.amount, Claim.status, Claim.due_date)
                               .where(Claim.eligibility == "Eligible", Claim.status != "Draft")).all()
    zero = Decimal("0.00")
    total = recovered = overdue_amount = zero
    overdue_count = 0
    clients = {}
    today = date.today()
    for name, amount, status, due in rows:
        client = clients.setdefault(name, {"client_name": name, "total": zero, "recovered": zero, "outstanding": zero})
        total += amount
        client["total"] += amount
        if status == "Recovered":
            recovered += amount
            client["recovered"] += amount
        else:
            client["outstanding"] += amount
            if due and due < today:
                overdue_count += 1
                overdue_amount += amount
    return dict(currency="INR", total=str(total), recovered=str(recovered), outstanding=str(total - recovered),
                recovery_rate=float(round(recovered * 100 / total, 1)) if total else 0,
                overdue_count=overdue_count, overdue_amount=str(overdue_amount),
                clients=[{key: str(value) for key, value in row.items()}
                         for row in sorted(clients.values(), key=lambda row: -row["total"])])


def seed_demo():
    samples = [
        ("meta", "Northstar Studio", "Meta Ads campaign", "Meta", 12000, "Advertising", "Ready", "Eligible",
         "§ 1", "Approved advertising expenses are reimbursable."),
        ("canva", "Northstar Studio", "Canva subscription", "Canva", 1500, "Software", "Sent", "Eligible",
         "§ 2", "Project-specific software expenses are reimbursable up to INR 5,000 per month."),
        ("uber", "Northstar Studio", "Client meeting travel", "Uber", 850, "Travel", "Recovered", "Eligible",
         "§ 3", "Client meeting travel is reimbursable up to INR 2,000 per trip."),
        ("meal", "Northstar Studio", "Internal team meal", "Starbucks", 650, "Meals", "Draft", "Ineligible",
         "§ 4", "Internal meals and office equipment are excluded."),
        ("keyboard", "Northstar Studio", "Office keyboard", "Amazon", 2500, "Equipment", "Draft", "Ineligible",
         "§ 4", "Internal meals and office equipment are excluded."),
        ("launch", "Fieldwork Labs", "Launch campaign", "Meta", 8200, "Advertising", "Recovered", "Eligible",
         "§ 1", "Approved advertising expenses are reimbursable."),
        ("workshop", "Forma Partners", "Workshop travel", "Uber", 1750, "Travel", "Acknowledged", "Eligible",
         "§ 3", "Client meeting travel is reimbursable up to INR 2,000 per trip."),
    ]
    today = date.today()
    with Session() as session:
        for index, (key, client, title, merchant, amount, category, status, eligibility, clause, excerpt) in enumerate(samples):
            existing = session.get(Claim, f"demo-{key}")
            if existing:
                if existing.status in {"Sent", "Acknowledged"} and not existing.share_token:
                    existing.share_token = token_urlsafe(32)
                continue
            session.add(Claim(id=f"demo-{key}", client_name=client, project_name="Client rollout",
                              expense_title=title, merchant=merchant, amount=Decimal(amount), currency="INR",
                              category=category, expense_date=today - timedelta(days=index + 14),
                              contract_clause=clause, contract_excerpt=excerpt,
                              justification=f"{title} was assessed against {clause} in the fictional agreement.",
                              receipt_reference=f"DEMO-{index + 1:03}", eligibility=eligibility, status=status,
                              source="Demo", due_date=today + timedelta(days=7-index*3),
                              share_token=token_urlsafe(32) if status in {"Sent", "Acknowledged"} else None,
                              response_decision="Acknowledged" if status == "Acknowledged" else None))
        save(session)
