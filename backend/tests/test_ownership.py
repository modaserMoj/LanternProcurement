from app.pipeline.case_run import pick_area_owners


class U:
    def __init__(self, id, name, areas):
        self.id, self.name, self.expertise_areas = id, name, areas


def test_most_specialised_person_owns_shared_area():
    owners = pick_area_owners([U(3, "Anthony", ["infra", "legal"]), U(4, "Mina", ["legal"])])
    assert owners["legal"].name == "Mina" and owners["infra"].name == "Anthony"


def test_tie_breaks_alphabetically():
    owners = pick_area_owners([U(4, "Mina", ["legal"]), U(9, "Ava", ["legal"])])
    assert owners["legal"].name == "Ava"


def test_uncovered_area_has_no_owner():
    assert "records" not in pick_area_owners([U(4, "Mina", ["legal"])])
