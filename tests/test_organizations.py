from uuid import uuid4


def get_token(client):
    client.post(
        "/api/v1/auth/register",
        json={
            "email": "owner@example.com",
            "password": "password123",
            "full_name": "Owner",
        },
    )

    response = client.post(
        "/api/v1/auth/login",
        data={
            "username": "owner@example.com",
            "password": "password123",
        },
    )

    return response.json()["access_token"]


def auth_header(token):
    return {
        "Authorization": f"Bearer {token}"
    }


def organization_payload(
    name="Cybrez",
    slug="cybrez",
    description="Testing organization",
):
    return {
        "name": name,
        "slug": slug,
        "description": description,
        "logo_url": None,
    }


def create_organization(client, token):
    response = client.post(
        "/api/v1/organizations",
        json=organization_payload(),
        headers=auth_header(token),
    )

    assert response.status_code == 201

    return response.json()["public_id"]


def test_create_organization(client):
    token = get_token(client)

    response = client.post(
        "/api/v1/organizations",
        json=organization_payload(),
        headers=auth_header(token),
    )

    assert response.status_code == 201
    assert response.json()["name"] == "Cybrez"
    assert response.json()["slug"] == "cybrez"
    assert response.json()["organization_type"] == "general"
    assert "public_id" in response.json()


def test_create_school_organization(client):
    token = get_token(client)
    payload = organization_payload(name="School")
    payload["organization_type"] = "school"

    response = client.post(
        "/api/v1/organizations",
        json=payload,
        headers=auth_header(token),
    )

    assert response.status_code == 201
    assert response.json()["organization_type"] == "school"


def test_create_organization_rejects_unknown_type(client):
    token = get_token(client)
    payload = organization_payload()
    payload["organization_type"] = "university"

    response = client.post(
        "/api/v1/organizations",
        json=payload,
        headers=auth_header(token),
    )

    assert response.status_code == 422


def test_list_organizations(client):
    token = get_token(client)

    client.post(
        "/api/v1/organizations",
        json=organization_payload(),
        headers=auth_header(token),
    )

    response = client.get(
        "/api/v1/organizations/",
        headers=auth_header(token),
    )

    assert response.status_code == 200
    assert len(response.json()) == 1


def test_get_organization(client):
    token = get_token(client)

    created = client.post(
        "/api/v1/organizations",
        json=organization_payload(),
        headers=auth_header(token),
    )

    organization_public_id = created.json()["public_id"]

    response = client.get(
        f"/api/v1/organizations/{organization_public_id}",
        headers=auth_header(token),
    )

    assert response.status_code == 200
    assert response.json()["public_id"] == organization_public_id


def test_update_organization(client):
    token = get_token(client)

    created = client.post(
        "/api/v1/organizations",
        json=organization_payload(),
        headers=auth_header(token),
    )

    organization_public_id = created.json()["public_id"]

    response = client.put(
        f"/api/v1/organizations/{organization_public_id}",
        json=organization_payload(
            name="New Name",
            slug="new-name",
            description="Updated",
        ),
        headers=auth_header(token),
    )

    assert response.status_code == 200
    assert response.json()["name"] == "New Name"
    assert response.json()["slug"] == "new-name"


def test_update_organization_type(client):
    token = get_token(client)
    created = client.post(
        "/api/v1/organizations",
        json=organization_payload(),
        headers=auth_header(token),
    )
    organization_public_id = created.json()["public_id"]

    response = client.put(
        f"/api/v1/organizations/{organization_public_id}",
        json={"organization_type": "school"},
        headers=auth_header(token),
    )

    assert response.status_code == 200
    assert response.json()["organization_type"] == "school"


def test_delete_organization(client):
    token = get_token(client)

    created = client.post(
        "/api/v1/organizations",
        json=organization_payload(
            name="Delete Me",
            slug="delete-me",
            description="Delete",
        ),
        headers=auth_header(token),
    )

    organization_public_id = created.json()["public_id"]

    response = client.delete(
        f"/api/v1/organizations/{organization_public_id}",
        headers=auth_header(token),
    )

    assert response.status_code == 204

    response = client.get(
        f"/api/v1/organizations/{organization_public_id}",
        headers=auth_header(token),
    )

    assert response.status_code == 404


def test_get_nonexistent_organization(client):
    token = get_token(client)

    fake_uuid = uuid4()

    response = client.get(
        f"/api/v1/organizations/{fake_uuid}",
        headers=auth_header(token),
    )

    assert response.status_code == 404


def test_organization_units_use_public_parent_ids_and_can_clear_parent(client):
    token = get_token(client)
    organization_id = create_organization(client, token)
    headers = auth_header(token)

    parent_response = client.post(
        f"/api/v1/organizations/{organization_id}/units",
        json={"name": "Engineering"},
        headers=headers,
    )
    assert parent_response.status_code == 201, parent_response.text
    parent = parent_response.json()
    assert parent["parent_unit_id"] is None

    child_response = client.post(
        f"/api/v1/organizations/{organization_id}/units",
        json={"name": "Platform", "parent_unit_id": parent["public_id"]},
        headers=headers,
    )
    assert child_response.status_code == 201, child_response.text
    child = child_response.json()
    assert child["parent_unit_id"] == parent["public_id"]

    clear_response = client.put(
        f"/api/v1/organizations/{organization_id}/units/{child['public_id']}",
        json={"parent_unit_id": None},
        headers=headers,
    )
    assert clear_response.status_code == 200, clear_response.text
    assert clear_response.json()["parent_unit_id"] is None


def test_organization_unit_rejects_parenting_to_descendant(client):
    token = get_token(client)
    organization_id = create_organization(client, token)
    headers = auth_header(token)

    parent = client.post(
        f"/api/v1/organizations/{organization_id}/units",
        json={"name": "Parent"},
        headers=headers,
    ).json()
    child_response = client.post(
        f"/api/v1/organizations/{organization_id}/units",
        json={"name": "Child", "parent_unit_id": parent["public_id"]},
        headers=headers,
    )
    assert child_response.status_code == 201, child_response.text
    child = child_response.json()

    response = client.put(
        f"/api/v1/organizations/{organization_id}/units/{parent['public_id']}",
        json={"parent_unit_id": child["public_id"]},
        headers=headers,
    )

    assert response.status_code == 400


def test_organization_unit_with_children_cannot_be_deleted(client):
    token = get_token(client)
    organization_id = create_organization(client, token)
    headers = auth_header(token)

    root = client.post(
        f"/api/v1/organizations/{organization_id}/units",
        json={"name": "Root"},
        headers=headers,
    ).json()
    deleted_parent = client.post(
        f"/api/v1/organizations/{organization_id}/units",
        json={"name": "Temporary", "parent_unit_id": root["public_id"]},
        headers=headers,
    ).json()
    child = client.post(
        f"/api/v1/organizations/{organization_id}/units",
        json={"name": "Child", "parent_unit_id": deleted_parent["public_id"]},
        headers=headers,
    ).json()

    delete_response = client.delete(
        f"/api/v1/organizations/{organization_id}/units/{deleted_parent['public_id']}",
        headers=headers,
    )
    assert delete_response.status_code == 409
    assert "1 department under it" in delete_response.json()["detail"]

    child_url = f"/api/v1/organizations/{organization_id}/units/{child['public_id']}"
    assert client.delete(child_url, headers=headers).status_code == 204
    parent_url = (
        f"/api/v1/organizations/{organization_id}/units/{deleted_parent['public_id']}"
    )
    assert client.delete(parent_url, headers=headers).status_code == 204
