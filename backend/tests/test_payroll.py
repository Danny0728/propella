from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import pytest

from periods import BUSINESS_TIMEZONE
from test_sales import deal, make_unit, meet

NOW = datetime.now(BUSINESS_TIMEZONE)
THIS = {"month": NOW.month, "year": NOW.year}
NEXT = (NOW.year + NOW.month // 12, NOW.month % 12 + 1)


@pytest.fixture
def paid_org(org):
    org.db.org_config.insert_one({
        "_id": "c", "org_id": "acme", "monthly_target_meetings": 2, "base_payout_per_meeting": 500,
        "bonus_payout_above_target": 1000, "commission_percentage": 1, "usd_to_inr_rate": 80, "app_name": "Acme",
    })
    return org


def generate(org, period=THIS, key="admin"):
    res = org.call(key, "POST", "/api/hr/payroll/generate", json=period)
    assert res.status_code == 200, res.text
    return {r["user_id"]: r for r in res.json()["records"]}


def incentive(org, amount=10):
    made = org.call("admin", "POST", "/api/hr/incentives", json={"user_id": org.uid("exec"), "amount": amount, "reason": "r"})
    if made.status_code == 403:  # admins approve, HR creates
        org.add("hr", "hr", "admin")
        made = org.call("hr", "POST", "/api/hr/incentives", json={"user_id": org.uid("exec"), "amount": amount, "reason": "r"})
    assert made.status_code == 200, made.text
    url = f"/api/hr/incentives/{made.json()['id']}/approve"
    assert org.call("admin", "PUT", url, json={"status": "approved"}).status_code == 200
    return url


def test_payslip_adds_up_in_rupees(paid_org):
    org, lead = paid_org, paid_org.lead("exec")
    for _ in range(3):
        m = meet(org, "exec", lead).json()
        org.call("exec", "PUT", f"/api/meetings/{m['id']}", json={"status": "completed"})
    meet(org, "exec", lead)  # only scheduled, so not paid
    d = deal(org, lead, make_unit(org), 5000).json()
    org.call("admin", "PUT", f"/api/deals/{d['id']}", json={"status": "closed"})
    incentive(org)

    slip = generate(org)[org.uid("exec")]
    assert (slip["meeting_payout"], slip["bonus"]) == (1000, 1000)
    assert (slip["commission"], slip["incentives"]) == (50 * 80, 10 * 80)
    assert slip["total"] == 1000 + 1000 + 4000 + 800
    assert slip["currency"] == "INR"


def test_regenerating_updates_the_same_payslip(paid_org):
    first = generate(paid_org)[paid_org.uid("exec")]
    incentive(paid_org)
    second = generate(paid_org)[paid_org.uid("exec")]
    assert (first["id"], first["incentives"], second["incentives"]) == (second["id"], 0, 800)
    assert paid_org.db.payroll.count_documents({"user_id": paid_org.uid("exec")}) == 1


def test_incentive_is_paid_in_one_month_only(paid_org):
    org = paid_org
    incentive(org)
    org.db.incentives.update_many({}, {"$set": {"updated_at": "2026-01-15T00:00:00"}})
    pay = lambda m: generate(org, {"month": m, "year": 2026})[org.uid("exec")]["incentives"]
    assert pay(1) == 800
    assert pay(2) == 0
    assert pay(1) == 800  # regenerating keeps it


def test_incentive_is_not_paid_before_its_approval(paid_org):
    incentive(paid_org)
    assert generate(paid_org, {"month": 1, "year": 2020})[paid_org.uid("exec")]["incentives"] == 0
    assert generate(paid_org)[paid_org.uid("exec")]["incentives"] == 800


def test_decided_incentive_cannot_be_changed(paid_org):
    url = incentive(paid_org)
    assert paid_org.call("admin", "PUT", url, json={"status": "rejected"}).status_code == 404


def test_archived_work_is_not_paid(paid_org):
    org, lead = paid_org, paid_org.lead("exec")
    m = meet(org, "exec", lead).json()
    org.call("exec", "PUT", f"/api/meetings/{m['id']}", json={"status": "completed"})
    d = deal(org, lead, make_unit(org)).json()
    org.call("admin", "PUT", f"/api/deals/{d['id']}", json={"status": "closed"})
    org.call("admin", "DELETE", f"/api/meetings/{m['id']}")
    org.call("admin", "DELETE", f"/api/deals/{d['id']}")
    assert generate(org)[org.uid("exec")]["total"] == 0


def test_who_sees_which_payslips(paid_org, rival):
    org = paid_org
    slips = generate(org)
    seen = lambda o, key: {p["user_id"] for p in o.call(key, "GET", "/api/hr/payroll").json()}
    assert seen(org, "admin") == {org.uid(k) for k in ("exec", "exec2", "other_exec")}
    assert seen(org, "manager") == {org.uid("exec"), org.uid("exec2")}
    assert seen(org, "exec") == {org.uid("exec")}
    assert seen(rival, "admin") == set()
    assert seen(org, "marketing") == set()
    assert org.call("exec", "GET", f"/api/hr/payroll?user_id={org.uid('exec2')}").json() == []

    url = f"/api/hr/payroll/{slips[org.uid('exec')]['id']}/pdf"
    assert org.client.get(url).status_code == 401
    for o, key, code in ((org, "exec", 200), (org, "manager", 200), (org, "exec2", 404), (rival, "admin", 404)):
        assert o.call(key, "GET", url).status_code == code


def test_pdf_survives_names_outside_latin(paid_org):
    paid_org.db.users.update_one({"_id": paid_org.uid("exec")}, {"$set": {"full_name": "\u0906\u0936\u093e"}})
    slip = generate(paid_org)[paid_org.uid("exec")]
    res = paid_org.call("exec", "GET", f"/api/hr/payroll/{slip['id']}/pdf")
    assert res.status_code == 200 and res.content.startswith(b"%PDF")


def test_generate_limits(paid_org):
    post = lambda key, body: paid_org.call(key, "POST", "/api/hr/payroll/generate", json=body).status_code
    assert post("manager", THIS) == 403
    assert post("admin", {"month": 13, "year": 2026}) == 422
    assert post("admin", {"month": NEXT[1], "year": NEXT[0]}) == 400


def test_missed_target_flag_needs_two_months(paid_org):
    pay = lambda m: generate(paid_org, {"month": m, "year": 2026})[paid_org.uid("exec")]["missed_target_twice"]
    assert (pay(3), pay(4)) == (False, True)


def test_target_flag_uses_the_target_of_its_own_month(paid_org):
    org = paid_org
    org.db.meetings.insert_many([{
        "_id": f"{month}{i}", "org_id": "acme", "agent_id": org.uid("exec"), "is_deleted": False,
        "status": "completed", "meeting_date": f"2026-0{month}-05",
    } for month in (3, 4) for i in range(2)])
    generate(org, {"month": 3, "year": 2026})
    org.call("admin", "PUT", "/api/config", json={"monthly_target_meetings": 5})
    assert generate(org, {"month": 4, "year": 2026})[org.uid("exec")]["missed_target_twice"] is False


def test_concurrent_runs_make_one_payslip_each(paid_org):
    for month in range(1, 9):
        run = lambda _: generate(paid_org, {"month": month, "year": 2026})
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(run, range(4)))
        assert paid_org.db.payroll.count_documents({"month": month}) == 3


def test_payslip_id_is_fixed_by_person_and_month(paid_org):
    # This is what stops two runs at the same moment from both inserting
    slip = generate(paid_org, {"month": 3, "year": 2026})[paid_org.uid("exec")]
    assert slip["id"] == f"acme-{paid_org.uid('exec')}-2026-03"


def test_anyone_paid_can_read_their_payslip(paid_org):
    d = deal(paid_org, paid_org.lead("admin", assigned_to=paid_org.uid("marketing")), make_unit(paid_org), 5000).json()
    paid_org.call("admin", "PUT", f"/api/deals/{d['id']}", json={"status": "closed"})
    slip = generate(paid_org)[paid_org.uid("marketing")]
    assert [p["id"] for p in paid_org.call("marketing", "GET", "/api/hr/payroll").json()] == [slip["id"]]
    assert paid_org.call("marketing", "GET", f"/api/hr/payroll/{slip['id']}/pdf").status_code == 200


@pytest.mark.parametrize("query", ["month=13", "year=99"])
def test_report_rejects_impossible_dates(org, query):
    assert org.call("admin", "GET", f"/api/reports/user/{org.uid('exec')}?{query}").status_code == 422


def test_everyone_who_earned_is_paid(paid_org):
    org, unit = paid_org, make_unit(paid_org)
    for who in ("manager", "exec"):
        d = deal(org, org.lead(who), unit, 5000).json()
        org.call("admin", "PUT", f"/api/deals/{d['id']}", json={"status": "closed"})
    org.call("admin", "POST", f"/api/users/{org.uid('exec')}/deactivate")
    slips = generate(org)
    assert slips[org.uid("manager")]["total"] == slips[org.uid("exec")]["total"] == 4000
    assert org.uid("manager2") not in slips


def test_deal_month_follows_local_time(paid_org):
    d = deal(paid_org, paid_org.lead("exec"), make_unit(paid_org), 5000).json()
    # 1 February 02:00 in India
    paid_org.db.deals.update_one({"_id": d["id"]}, {"$set": {"status": "closed", "closed_at": "2026-01-31T20:30:00"}})
    pay = lambda m: generate(paid_org, {"month": m, "year": 2026})[paid_org.uid("exec")]["deal_count"]
    assert (pay(1), pay(2)) == (0, 1)


def test_changed_totals_are_audited(paid_org):
    generate(paid_org)
    incentive(paid_org)
    generate(paid_org)
    generate(paid_org)  # nothing changed, nothing logged
    logs = paid_org.call("admin", "GET", "/api/audit-logs?entity_type=payroll").json()["logs"]
    changed = [x for x in logs if x["old_value"]["total"] is not None]
    assert [(x["old_value"]["total"], x["new_value"]["total"]) for x in changed] == [(0, 800)]


# ---- Audit log -----------------------------------------------------------

def test_audit_log_records_changes_without_secrets(paid_org, rival):
    org = paid_org
    lead = org.lead("exec")
    org.call("exec", "PUT", f"/api/leads/{lead['id']}", json={"status": "contacted", "name": "L"})
    org.call("admin", "POST", f"/api/users/{org.uid('exec2')}/reset-password")
    org.call("admin", "PUT", "/api/config", json={"app_name": "New", "usd_to_inr_rate": 80})
    logs = org.call("admin", "GET", "/api/audit-logs").json()
    assert logs["total"] == 4, logs
    by_action = {(x["entity_type"], x["action"]): x for x in logs["logs"]}
    change = by_action["lead", "update"]
    assert (change["old_value"], change["new_value"]) == ({"status": "new"}, {"status": "contacted"})
    assert change["user_name"] == "exec"
    assert by_action["config", "update"]["new_value"] == {"app_name": "New"}
    assert "password_hash" not in str(logs)

    assert org.call("admin", "GET", "/api/audit-logs?entity_type=lead").json()["total"] == 2
    assert org.call("manager", "GET", "/api/audit-logs").status_code == 403
    assert rival.call("admin", "GET", "/api/audit-logs").json()["total"] == 0


@pytest.mark.parametrize("body", [
    {"usd_to_inr_rate": 0}, {"base_payout_per_meeting": -1}, {"commission_percentage": 101}, {"rechurn_days": 0},
])
def test_config_rejects_values_that_break_pay(org, body):
    assert org.call("admin", "PUT", "/api/config", json=body).status_code == 422


def test_config_created_by_upsert_can_be_audited(org):
    for name in ("One", "Two"):
        org.call("admin", "PUT", "/api/config", json={"app_name": name})
    assert org.call("admin", "GET", "/api/audit-logs").json()["total"] == 2
