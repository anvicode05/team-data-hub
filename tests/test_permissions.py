"""Pure permission tests: the role rules, with no web server or database involved."""
from app.permissions import (Principal, Team, can_add_member, can_administer, can_assign_role,
                             can_manage_team, can_view_team)

EQUITIES = Team(id=1, org_id=1, name="Equities")
TECH = Team(id=3, org_id=2, name="Tech Research")

ADMIN = Principal(1, "admin@x", "A", None, True, {})
MANAGER = Principal(2, "mgr@x", "M", 1, False, {1: "manager", 2: "manager"})
MEMBER = Principal(3, "mem@x", "E", 1, False, {1: "member"})
OUTSIDER = Principal(6, "out@x", "O", 2, False, {3: "member"})


def test_admin_can_do_everything():
    assert can_view_team(ADMIN, TECH) and can_manage_team(ADMIN, TECH)
    assert can_administer(ADMIN) and can_assign_role(ADMIN, "manager")


def test_member_can_view_but_not_manage_own_team():
    assert can_view_team(MEMBER, EQUITIES)
    assert not can_manage_team(MEMBER, EQUITIES)


def test_nobody_sees_another_orgs_team():
    assert not can_view_team(MEMBER, TECH)
    assert not can_view_team(MANAGER, TECH)
    assert not can_view_team(OUTSIDER, EQUITIES)


def test_manager_manages_only_own_teams():
    assert can_manage_team(MANAGER, EQUITIES)
    assert not can_manage_team(MANAGER, TECH)


def test_manager_cannot_create_managers_or_administer():
    assert can_assign_role(MANAGER, "member")
    assert not can_assign_role(MANAGER, "manager")
    assert not can_administer(MANAGER)


def test_manager_cannot_pull_in_people_from_another_org():
    assert can_add_member(MANAGER, EQUITIES, new_member_org_id=1)
    assert can_add_member(MANAGER, EQUITIES, new_member_org_id=None)  # brand-new invite
    assert not can_add_member(MANAGER, EQUITIES, new_member_org_id=2)
