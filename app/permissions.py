"""Who may do what. Pure functions, no web or database code, so they're trivial to test.

A Principal is the signed-in user plus their team roles, loaded fresh from the DB on every
request. Changing someone's role in the DB therefore takes effect on their next click.

Permission matrix (also in the README):

| Action                                   | Admin | Manager (own team)    | Member |
|------------------------------------------|:-----:|:---------------------:|:------:|
| View a team dashboard                    | all   | own teams             | own    |
| Add / remove watchlist symbols           | yes   | yes                   | no     |
| Add / remove Members of a team           | yes   | yes, own org only     | no     |
| Make someone a Manager                   | yes   | no                    | no     |
| Create orgs, teams, users; set admins    | yes   | no                    | no     |
| See pipeline health and raw-data errors  | yes   | no                    | no     |
"""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Principal:
    id: int
    email: str
    full_name: str | None
    org_id: int | None
    is_admin: bool
    team_roles: dict[int, str] = field(default_factory=dict)  # {team_id: 'manager' | 'member'}


@dataclass(frozen=True)
class Team:
    id: int
    org_id: int
    name: str


def can_view_team(p: Principal, team: Team) -> bool:
    return p.is_admin or team.id in p.team_roles


def can_manage_team(p: Principal, team: Team) -> bool:
    return p.is_admin or p.team_roles.get(team.id) == "manager"


def can_add_member(p: Principal, team: Team, new_member_org_id: int | None) -> bool:
    """Managers may only add people from the team's own organisation."""
    if p.is_admin:
        return new_member_org_id in (None, team.org_id)
    return can_manage_team(p, team) and new_member_org_id in (None, team.org_id)


def can_assign_role(p: Principal, role: str) -> bool:
    return p.is_admin or role == "member"


def can_administer(p: Principal) -> bool:
    return p.is_admin
