"""Small helpers for tests with several people and organizations."""
API = "/api/v1"


def ok(response, status=(200, 201, 204)):
    assert response.status_code in status, response.text
    return response.json() if response.content else None


def make_user(client, name):
    email = f"{name}@example.com"
    user = ok(
        client.post(
            f"{API}/auth/register",
            json={"email": email, "password": "password123", "full_name": name},
        )
    )
    token = ok(
        client.post(
            f"{API}/auth/login",
            data={"username": email, "password": "password123"},
        )
    )["access_token"]
    return {
        "id": user["public_id"],
        "email": email,
        "name": name,
        "headers": {"Authorization": f"Bearer {token}"},
    }


class Team:
    """One organization with a member for each role."""

    def __init__(self, client, prefix, organization_type="general"):
        self.client = client
        self.users = {"owner": make_user(client, f"{prefix}owner")}
        organization = ok(
            client.post(
                f"{API}/organizations",
                json={"name": f"{prefix}org", "organization_type": organization_type},
                headers=self.users["owner"]["headers"],
            )
        )
        self.id = organization["public_id"]
        self.url = f"{API}/organizations/{self.id}"
        roles = ["admin", "manager", "employee", "viewer"]
        if organization_type == "school":
            roles.append("student")
        for role in roles:
            self.add(role, make_user(client, f"{prefix}{role}"), role)

    def add(self, key, user, role, **values):
        self.users[key] = user
        ok(self.call("owner", "post", "/members", json={"user_id": user["id"], "role": role, **values}))

    def call(self, who, method, path="", **kwargs):
        """``path`` starts at the organization, unless it starts with /api."""
        url = path if path.startswith("/api") else self.url + path
        return getattr(self.client, method)(
            url, headers=self.users[who]["headers"], **kwargs
        )

    def statuses(self, method, path, who=None, **kwargs):
        return {
            role: self.call(role, method, path, **kwargs).status_code
            for role in who or self.users
        }

    def make_task(self, assignee="employee", **values):
        project = ok(self.call("owner", "post", f"{API}/projects/{self.id}", json={"name": "Work"}))
        return ok(
            self.call(
                "owner",
                "post",
                f"{API}/projects/{project['public_id']}/tasks",
                json={
                    "title": "Fix door",
                    "status": "todo",
                    "priority": "medium",
                    "assignee_id": self.users[assignee]["id"],
                    **values,
                },
            )
        )
