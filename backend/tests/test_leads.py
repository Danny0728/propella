import io

import openpyxl
import pytest


def test_lead_without_owner_goes_to_creator(org):
    lead = org.lead("exec", budget="", assigned_to="")
    assert lead["assigned_to"] == org.uid("exec")
    assert lead["budget"] is None
    assert org.lead_ids("exec") == {lead["id"]}


def test_budget_with_commas_and_phone_normalised(org):
    lead = org.lead(budget="50,000")
    assert lead["budget"] == 50000
    assert lead["phone"] == "+919876543210"


@pytest.mark.parametrize("body", [{"phone": ""}, {"phone": "12"}])
def test_phone_required(org, body):
    assert org.call("exec", "POST", "/api/leads", json=body).status_code == 400


def test_visibility_follows_the_team(org):
    mine, theirs = org.lead("exec"), org.lead("other_exec")
    assert org.lead_ids("exec") == {mine["id"]}
    assert org.lead_ids("exec2") == set()
    assert org.lead_ids("manager") == {mine["id"]}
    for key in ("sales_lead", "director", "admin"):
        assert org.lead_ids(key) == {mine["id"], theirs["id"]}


def test_assigned_to_filter_cannot_widen_visibility(org):
    org.lead("other_exec")
    assert org.lead_ids("manager", f"?assigned_to={org.uid('other_exec')}") == set()


def test_search_cannot_widen_visibility(org):
    org.lead("other_exec", name="Secret")
    assert org.lead_ids("manager", "?search=Secret") == set()


@pytest.mark.parametrize("method,path,body", [
    ("GET", "", None), ("PUT", "", {"name": "x"}), ("DELETE", "", None),
    ("POST", "/activity", {"notes": "x"}), ("GET", "/timeline", None),
])
def test_cannot_touch_leads_of_another_team_or_org(org, rival, method, path, body):
    lead = org.lead("other_exec")
    url = f"/api/leads/{lead['id']}{path}"
    assert org.call("exec", method, url, json=body).status_code == 404
    assert org.call("manager", method, url, json=body).status_code == 404
    assert rival.call("admin", method, url, json=body).status_code == 404
    assert org.call("other_exec", method, url, json=body).status_code == 200


def test_executive_cannot_reassign(org):
    lead = org.lead("exec")
    url = f"/api/leads/{lead['id']}"
    assert org.call("exec", "PUT", url, json={"assigned_to": org.uid("exec2")}).status_code == 403
    # Sending the current owner back unchanged is fine
    assert org.call("exec", "PUT", url, json={"assigned_to": org.uid("exec"), "name": "N"}).status_code == 200


def test_manager_assigns_only_within_team(org, rival):
    lead = org.lead("exec")
    url = f"/api/leads/{lead['id']}"
    assert org.call("manager", "PUT", url, json={"assigned_to": org.uid("exec2")}).status_code == 200
    for outsider in (org.uid("other_exec"), rival.uid("exec"), "nobody"):
        assert org.call("manager", "PUT", url, json={"assigned_to": outsider}).status_code == 400
        res = org.call("manager", "POST", "/api/leads/assign",
                       json={"lead_ids": [lead["id"]], "user_ids": [outsider]})
        assert res.status_code == 400


def test_bulk_assign_rejects_leads_of_another_team(org):
    mine, theirs = org.lead("exec"), org.lead("other_exec")
    res = org.call("manager", "POST", "/api/leads/assign",
                   json={"lead_ids": [mine["id"], theirs["id"]], "user_ids": [org.uid("exec2")]})
    assert res.status_code == 404
    assert org.lead_ids("exec") == {mine["id"]}


def test_cannot_assign_to_deactivated_user(org):
    lead = org.lead("exec")
    org.call("admin", "POST", f"/api/users/{org.uid('exec2')}/deactivate")
    res = org.call("manager", "PUT", f"/api/leads/{lead['id']}", json={"assigned_to": org.uid("exec2")})
    assert res.status_code == 400


def test_leads_of_deactivated_user_stay_visible_to_manager(org):
    lead = org.lead("exec")
    org.call("admin", "POST", f"/api/users/{org.uid('exec')}/deactivate")
    assert org.lead_ids("manager") == {lead["id"]}


@pytest.mark.parametrize("mode", ["selective", "random_selected", "fully_random"])
def test_assign_modes_share_leads_evenly(org, mode):
    ids = [org.lead("admin")["id"] for _ in range(6)]
    users = [org.uid("exec"), org.uid("exec2"), org.uid("other_exec")]
    res = org.call("admin", "POST", "/api/leads/assign",
                   json={"lead_ids": ids, "user_ids": users, "mode": mode})
    assert res.status_code == 200, res.text
    assert [org.db.leads.count_documents({"assigned_to": u}) for u in users] == [2, 2, 2]


def test_unassign(org):
    lead = org.lead("exec")
    assert org.call("manager", "PUT", f"/api/leads/{lead['id']}", json={"assigned_to": None}).status_code == 200
    assert org.lead_ids("admin", "?assigned=false") == {lead["id"]}
    assert org.lead_ids("admin", "?assigned=true") == set()


@pytest.mark.parametrize("search", ["+91", "(", "98765", "l"])
def test_search_handles_special_characters(org, search):
    lead = org.lead("exec")
    res = org.call("exec", "GET", "/api/leads", params={"search": search})
    assert res.status_code == 200
    assert [x["id"] for x in res.json()["leads"]] == ([] if search == "(" else [lead["id"]])


def test_pagination_and_summary(org):
    for status in ("new", "new", "won"):
        org.lead("exec", status=status)
    page = org.call("exec", "GET", "/api/leads?limit=2&skip=2").json()
    assert (page["total"], len(page["leads"])) == (3, 1)
    summary = org.call("exec", "GET", "/api/leads/summary").json()
    assert summary == {"total": 3, "by_status": {"new": 2, "won": 1}}


def test_archive_restore_and_permanent_delete(org):
    lead = org.lead("exec")
    url = f"/api/leads/{lead['id']}"
    assert org.call("admin", "DELETE", url + "?permanent=true").status_code == 404  # archive first
    assert org.call("exec", "DELETE", url).status_code == 200
    assert org.lead_ids("exec") == set()
    assert org.lead_ids("exec", "?include_deleted=true") == {lead["id"]}
    assert org.call("other_exec", "POST", url + "/restore").status_code == 404
    assert org.call("exec", "POST", url + "/restore").status_code == 200
    assert org.lead_ids("exec") == {lead["id"]}
    org.call("exec", "DELETE", url)
    assert org.call("exec", "DELETE", url + "?permanent=true").status_code == 403
    assert org.call("admin", "DELETE", url + "?permanent=true").status_code == 200


def test_notes_show_in_timeline(org):
    lead = org.lead("exec")
    url = f"/api/leads/{lead['id']}"
    res = org.call("exec", "POST", url + "/activity", json={"notes": "Called", "meeting_date": ""})
    assert res.status_code == 200
    labels = [e["label"] for e in org.call("exec", "GET", url + "/timeline").json()["events"]]
    assert labels == ["Note by exec: Called", "Assigned to exec"]


def test_rechurn_moves_only_stale_leads(org, rival):
    stale, fresh, reached = (org.lead("exec") for _ in range(3))
    other = rival.lead("exec")
    for o, lead in ((org, stale), (org, fresh), (org, reached), (rival, other)):
        o.call("exec", "PUT", f"/api/leads/{lead['id']}", json={"status": "not_picked"})
    org.call("exec", "PUT", f"/api/leads/{reached['id']}", json={"status": "interested"})
    org.db.leads.update_many({"_id": {"$in": [stale["id"], other["id"]]}}, {"$set": {"churn_date": "2020-01-01"}})

    assert org.call("manager", "POST", "/api/leads/process-rechurn").status_code == 403
    assert org.call("admin", "POST", "/api/leads/process-rechurn").json()["count"] == 1
    moved = org.db.leads.find_one({"_id": stale["id"]})
    assert moved["status"] == "new" and moved["assigned_to"] != org.uid("exec")
    assert org.db.leads.find_one({"_id": other["id"]})["status"] == "not_picked"
    assert org.db.leads.find_one({"_id": reached["id"]})["status"] == "interested"


CSV = (
    "Full Name,Mobile Number,Budget,Notes\n"
    'Asha,9876543210,"50,000",hi\n'
    "Ravi,9876543211,around 2 cr,call later\n"
    "No Phone,,,\n"
    ",,,\n"
)


def test_csv_upload(org):
    res = org.call("marketing", "POST", "/api/leads/upload", files={"file": ("Leads.CSV", CSV)})
    assert res.json()["count"] == 2 and res.json()["skipped"] == 1, res.text
    asha, ravi = org.db.leads.find().sort("name", 1)
    assert (asha["budget"], asha["phone"]) == (50000, "+919876543210")
    assert ravi["budget"] is None and ravi["description"] == "call later\nBudget: around 2 cr"
    # Uploaded leads are unassigned: the uploader and the admin see them, executives don't
    assert len(org.lead_ids("marketing")) == len(org.lead_ids("admin")) == 2
    assert org.lead_ids("exec") == set()


def test_xlsx_upload(org):
    book = openpyxl.Workbook()
    for row in (["Name", "Phone"], ["Asha", 9876543210]):
        book.active.append(row)
    buf = io.BytesIO()
    book.save(buf)
    res = org.call("admin", "POST", "/api/leads/upload", files={"file": ("a.xlsx", buf.getvalue())})
    assert res.json()["count"] == 1, res.text
    assert org.db.leads.find_one()["phone"] == "+919876543210"


@pytest.mark.parametrize("name,content", [
    ("a.pdf", b"x"), ("a.xlsx", b"not excel"), ("a.csv", b"\xff\xfe\x00"), ("a.csv", b"name\nAsha"), ("a.csv", b""),
])
def test_bad_uploads_rejected(org, name, content):
    res = org.call("admin", "POST", "/api/leads/upload", files={"file": (name, content)})
    assert res.status_code == 400
    assert org.db.leads.count_documents({}) == 0


def test_executive_cannot_upload(org):
    assert org.call("exec", "POST", "/api/leads/upload", files={"file": ("a.csv", CSV)}).status_code == 403


@pytest.mark.parametrize("budget", ["nan", "inf", "1e999", "abc"])
def test_unusable_budget_rejected(org, budget):
    res = org.call("exec", "POST", "/api/leads", json={"phone": "9876543210", "budget": budget})
    assert res.status_code == 422
    res = org.call("admin", "POST", "/api/leads/upload",
                   files={"file": ("a.csv", f"phone,budget\n9876543210,{budget}\n")})
    assert res.json()["count"] == 1
    assert org.call("admin", "GET", "/api/leads").json()["leads"][0]["budget"] is None


def test_rechurn_ignores_won_leads_still_flagged_by_older_versions(org):
    lead = org.lead("exec", status="won")
    org.db.leads.update_one({"_id": lead["id"]}, {"$set": {"churn_status": "holding", "churn_date": "2020-01-01"}})
    assert org.call("admin", "POST", "/api/leads/process-rechurn").json()["count"] == 0


def test_lead_created_as_not_picked_can_be_rechurned(org):
    lead = org.lead("exec", status="not_picked")
    assert lead["churn_status"] == "holding" and lead["churn_date"]


@pytest.mark.parametrize("text", [
    "Phone,Mobile\n9876543210,\n", "Phone,Contact\n9876543210,Asha\n", "Contact,Phone\nAsha,9876543210\n",
])
def test_upload_with_two_phone_columns(org, text):
    res = org.call("admin", "POST", "/api/leads/upload", files={"file": ("a.csv", text)})
    assert res.json()["count"] == 1, res.text
    assert org.db.leads.find_one()["phone"] == "+919876543210"


def test_manager_still_sees_team_lead_after_unassigning(org):
    lead = org.lead("exec")
    org.call("manager", "PUT", f"/api/leads/{lead['id']}", json={"assigned_to": None})
    assert org.lead_ids("manager") == {lead["id"]}
    assert org.lead_ids("manager2") == set()
