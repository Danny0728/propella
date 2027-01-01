from concurrent.futures import ThreadPoolExecutor
from datetime import date

import pytest

TODAY = date.today().isoformat()


@pytest.fixture
def unit(org):
    return make_unit(org)


def make_unit(org, price=200000):
    post = lambda path, body: org.call("admin", "POST", f"/api/v2/{path}", json=body).json()["id"]
    dev = post("developers", {"name": "Emaar"})
    project = post("projects", {"developer_id": dev, "name": "Marina"})
    unit = post("unit-types", {"project_id": project, "bedroom": "2 Bedroom", "unit_type": "Apartment", "price_usd": price})
    return {"dev": dev, "project": project, "id": unit}


# ---- Properties ----------------------------------------------------------

def test_tree_is_separate_per_org(org, rival, unit):
    tree = org.call("exec", "GET", "/api/v2/property-tree").json()["tree"]
    assert tree[0]["projects"][0]["unit_types"][0]["id"] == unit["id"]
    assert rival.call("admin", "GET", "/api/v2/property-tree").json()["tree"] == []


def test_cannot_build_on_or_archive_another_orgs_inventory(org, rival, unit):
    for path, body in (("projects", {"developer_id": unit["dev"], "name": "X"}),
                       ("unit-types", {"project_id": unit["project"], "bedroom": "1", "unit_type": "Villa"})):
        assert rival.call("admin", "POST", f"/api/v2/{path}", json=body).status_code == 404
    for path, doc_id in (("developers", unit["dev"]), ("projects", unit["project"]), ("unit-types", unit["id"])):
        assert rival.call("admin", "DELETE", f"/api/v2/{path}/{doc_id}").status_code == 404
    assert org.call("admin", "DELETE", f"/api/v2/unit-types/{unit['id']}").status_code == 200


def test_only_managers_of_properties_can_change_them(org):
    assert org.call("director", "POST", "/api/v2/developers", json={"name": "X"}).status_code == 403
    assert org.call("marketing", "GET", "/api/v2/property-tree").status_code == 403
    assert org.call("admin", "POST", "/api/v2/developers", json={"name": "  "}).status_code == 400


def test_lead_takes_its_label_from_the_unit(org, rival, unit):
    lead = org.lead("exec", property_interest_id=unit["id"], property_interest="ignored")
    label = "Emaar - Marina - 2 Bedroom Apartment"
    assert lead["property_interest"] == label
    # Saving again, even after the unit is archived, keeps the label
    org.call("admin", "DELETE", f"/api/v2/unit-types/{unit['id']}")
    res = org.call("exec", "PUT", f"/api/leads/{lead['id']}",
                   json={"name": "N", "property_interest_id": unit["id"], "property_interest": ""})
    assert res.status_code == 200
    assert org.call("exec", "GET", f"/api/leads/{lead['id']}").json()["property_interest"] == label
    res = rival.call("exec", "POST", "/api/leads", json={"phone": "9876543210", "property_interest_id": unit["id"]})
    assert res.status_code == 400


# ---- Meetings ------------------------------------------------------------

def meet(org, key, lead, **extra):
    return org.call(key, "POST", "/api/meetings", json={"lead_id": lead["id"], "meeting_date": TODAY, **extra})


def test_meeting_visibility(org, rival):
    meeting = meet(org, "exec", org.lead("exec")).json()
    ids = lambda o, key: [m["id"] for m in o.call(key, "GET", "/api/meetings").json()["meetings"]]
    for key in ("exec", "manager", "director", "admin"):
        assert ids(org, key) == [meeting["id"]]
    for o, key in ((org, "exec2"), (org, "manager2"), (rival, "admin")):
        assert ids(o, key) == []
        assert o.call(key, "PUT", f"/api/meetings/{meeting['id']}", json={"notes": "x"}).status_code == 404


def test_meeting_needs_a_visible_lead_and_own_org_unit(org, rival, unit):
    assert meet(org, "exec", org.lead("other_exec")).status_code == 404
    assert meet(org, "exec", rival.lead("exec")).status_code == 404
    assert meet(rival, "exec", rival.lead("exec"), property_id=unit["id"]).status_code == 400
    assert meet(org, "exec", org.lead("exec"), property_id=unit["id"]).json()["property_name"].startswith("Emaar")


def test_meeting_status_rules(org):
    lead = org.lead("exec")
    assert meet(org, "exec", lead, status="completed").json()["status"] == "scheduled"
    assert meet(org, "exec", lead, meeting_date="soon").status_code == 422
    meeting = meet(org, "exec", lead).json()
    put = lambda key, body: org.call(key, "PUT", f"/api/meetings/{meeting['id']}", json=body).status_code
    assert put("exec", {"status": "nonsense"}) == 400
    assert put("exec", {"status": "completed"}) == 200
    assert put("exec", {"meeting_date": "2020-01-01"}) == 400
    assert put("exec", {"notes": "went well"}) == 200
    assert put("admin", {"status": "no_show"}) == 200


# ---- Deals ---------------------------------------------------------------

def deal(org, lead, unit, value=100000):
    return org.call("admin", "POST", "/api/deals",
                    json={"lead_id": lead["id"], "property_id": unit["id"], "deal_value": value})


def test_commission_goes_to_the_lead_owner(org, unit):
    d = deal(org, org.lead("exec"), unit).json()
    assert (d["agent_id"], d["commission_amount"], d["status"]) == (org.uid("exec"), 1000, "pending")


def test_deal_access(org, rival, unit):
    d = deal(org, org.lead("exec"), unit).json()
    count = lambda o, key: o.call(key, "GET", "/api/deals").json()["total"]
    assert count(org, "admin") == count(org, "director") == 1
    assert count(rival, "admin") == 0
    assert org.call("exec", "GET", "/api/deals").status_code == 403
    url = f"/api/deals/{d['id']}"
    assert org.call("director", "PUT", url, json={"status": "closed"}).status_code == 403
    assert rival.call("admin", "PUT", url, json={"status": "closed"}).status_code == 404
    assert rival.call("admin", "DELETE", url).status_code == 404
    assert deal(rival, org.lead("exec"), unit).status_code == 404
    assert deal(rival, rival.lead("exec"), unit).status_code == 400


def test_closed_deal_is_final(org, unit):
    d = deal(org, org.lead("exec"), unit).json()
    put = lambda body: org.call("admin", "PUT", f"/api/deals/{d['id']}", json=body)
    assert put({"deal_value": 50000}).json()["commission_amount"] == 500
    assert put({"status": "pending"}).status_code == 400
    assert put({"status": "closed"}).json()["closed_at"]
    assert put({"status": "cancelled"}).status_code == 400
    assert put({"deal_value": 1}).status_code == 400
    assert org.call("admin", "GET", "/api/deals").json()["closed"] == {"count": 1, "value": 50000, "commission": 500}


def test_winning_a_lead_opens_one_deal(org, unit):
    lead = org.lead("exec", property_interest_id=unit["id"])
    for status in ("won", "contacted", "won"):
        org.call("exec", "PUT", f"/api/leads/{lead['id']}", json={"status": status})
    found = list(org.db.deals.find())
    assert len(found) == 1
    assert (found[0]["deal_value"], found[0]["agent_id"]) == (200000, org.uid("exec"))


def test_won_deal_without_a_price_cannot_close_until_it_has_one(org):
    org.lead("exec", status="won")
    url = f"/api/deals/{org.db.deals.find_one()['_id']}"
    assert org.call("admin", "PUT", url, json={"status": "closed"}).status_code == 400
    assert org.call("admin", "PUT", url, json={"deal_value": 1000, "status": "closed"}).status_code == 200


@pytest.mark.parametrize("value", [0, -5, "nan", 1e13])
def test_bad_deal_values(org, unit, value):
    assert deal(org, org.lead("exec"), unit, value).status_code == 422


def test_double_click_on_won_opens_one_deal(org):
    for _ in range(10):
        lead = org.lead("exec")
        win = lambda _: org.call("exec", "PUT", f"/api/leads/{lead['id']}", json={"status": "won"}).status_code
        with ThreadPoolExecutor(4) as pool:
            codes = list(pool.map(win, range(4)))
        assert 200 in codes and set(codes) <= {200, 409}
        assert org.db.deals.count_documents({"lead_id": lead["id"]}) == 1


@pytest.mark.parametrize("bulk", [True, False])
def test_won_lead_gets_its_deal_when_first_assigned(org, bulk):
    lead = org.lead("exec")
    url = f"/api/leads/{lead['id']}"
    org.call("admin", "PUT", url, json={"assigned_to": None})
    org.call("admin", "PUT", url, json={"status": "won"})
    assert org.db.deals.count_documents({}) == 0
    for who in ("exec", "exec2"):
        if bulk:
            org.call("admin", "POST", "/api/leads/assign", json={"lead_ids": [lead["id"]], "user_ids": [org.uid(who)]})
        else:
            org.call("admin", "PUT", url, json={"assigned_to": org.uid(who)})
    assert [d["agent_id"] for d in org.db.deals.find()] == [org.uid("exec")]


def test_meeting_booked_by_a_manager_counts_for_the_lead_owner(org):
    assert meet(org, "manager", org.lead("exec")).json()["agent_id"] == org.uid("exec")


def test_meeting_date_is_stored_in_one_format(org):
    assert meet(org, "exec", org.lead("exec"), meeting_date="20260131").json()["meeting_date"] == "2026-01-31"
