def create_user(client, email, name):
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "password123",
            "full_name": name,
        },
    )
    assert response.status_code == 201, response.text
    user = response.json()

    response = client.post(
        "/api/v1/auth/login",
        data={"username": email, "password": "password123"},
    )
    assert response.status_code == 200, response.text
    return user, response.json()["access_token"]


def headers(token):
    return {"Authorization": f"Bearer {token}"}


def create_persona(client, token, name, slug, *, directory_visible=True):
    response = client.post(
        "/api/v1/personas",
        json={
            "type": "professional",
            "display_name": name,
            "slug": slug,
            "bio": "An experienced service provider.",
            "is_public": True,
            "is_directory_visible": directory_visible,
        },
        headers=headers(token),
    )
    assert response.status_code == 201, response.text
    return response.json()


def create_service(client, token, persona_id, *, title="Research help", published=True):
    response = client.post(
        "/api/v1/services",
        json={
            "persona_public_id": persona_id,
            "title": title,
            "category": "Research",
            "summary": "Clear and actionable market research for your team.",
            "details": "I help organizations understand their customers and find evidence-based growth opportunities.",
            "rate_description": "By arrangement",
            "is_published": published,
        },
        headers=headers(token),
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_directory_only_returns_published_services_with_visible_personas(client):
    _, provider_token = create_user(client, "provider@example.com", "Provider")
    _, hidden_provider_token = create_user(
        client,
        "hidden@example.com",
        "Hidden Provider",
    )
    public_persona = create_persona(
        client,
        provider_token,
        "Provider Profile",
        "provider-profile",
    )
    hidden_persona = create_persona(
        client,
        hidden_provider_token,
        "Hidden Profile",
        "hidden-profile",
        directory_visible=False,
    )
    public_service = create_service(
        client,
        provider_token,
        public_persona["public_id"],
    )
    create_service(
        client,
        hidden_provider_token,
        hidden_persona["public_id"],
        title="Private research help",
        published=False,
    )

    response = client.get(
        "/api/v1/directory",
        headers=headers(provider_token),
    )

    assert response.status_code == 200, response.text
    assert [item["public_id"] for item in response.json()["services"]] == [
        public_service["public_id"],
    ]
    assert response.json()["organizations"] == []


def test_service_cannot_be_published_for_an_invisible_persona(client):
    _, provider_token = create_user(client, "private@example.com", "Private")
    persona = create_persona(
        client,
        provider_token,
        "Private Profile",
        "private-profile",
        directory_visible=False,
    )

    response = client.post(
        "/api/v1/services",
        json={
            "persona_public_id": persona["public_id"],
            "title": "Private service",
            "category": "Research",
            "summary": "Clear and actionable market research for your team.",
            "details": "I help organizations understand their customers and find evidence-based growth opportunities.",
            "is_published": True,
        },
        headers=headers(provider_token),
    )

    assert response.status_code == 400


def test_conversation_messages_are_visible_only_to_participants(client):
    _, provider_token = create_user(client, "provider@example.com", "Provider")
    _, requester_token = create_user(client, "requester@example.com", "Requester")
    _, outsider_token = create_user(client, "outsider@example.com", "Outsider")
    persona = create_persona(
        client,
        provider_token,
        "Provider Profile",
        "provider-profile",
    )
    service = create_service(client, provider_token, persona["public_id"])

    started = client.post(
        "/api/v1/messages/conversations",
        json={
            "service_offering_id": service["public_id"],
            "body": "Are you available next week?",
        },
        headers=headers(requester_token),
    )
    assert started.status_code == 201, started.text
    conversation_id = started.json()["public_id"]

    provider_inbox = client.get(
        "/api/v1/messages/conversations",
        headers=headers(provider_token),
    )
    assert provider_inbox.status_code == 200
    assert len(provider_inbox.json()) == 1
    assert provider_inbox.json()[0]["last_message"] == "Are you available next week?"

    reply = client.post(
        f"/api/v1/messages/conversations/{conversation_id}/messages",
        json={"body": "Yes, please send over the scope."},
        headers=headers(provider_token),
    )
    assert reply.status_code == 201, reply.text

    outsider_read = client.get(
        f"/api/v1/messages/conversations/{conversation_id}/messages",
        headers=headers(outsider_token),
    )
    assert outsider_read.status_code == 404

    requester_read = client.get(
        f"/api/v1/messages/conversations/{conversation_id}/messages",
        headers=headers(requester_token),
    )
    assert requester_read.status_code == 200
    assert [message["body"] for message in requester_read.json()] == [
        "Are you available next week?",
        "Yes, please send over the scope.",
    ]


def test_directory_organization_visibility_is_opt_in(client):
    _, owner_token = create_user(client, "org-owner@example.com", "Org Owner")
    created = client.post(
        "/api/v1/organizations",
        json={
            "name": "Public Org",
            "description": "A public organization profile.",
            "logo_url": "https://example.com/public-org.png",
        },
        headers=headers(owner_token),
    )
    assert created.status_code == 201, created.text
    organization_id = created.json()["public_id"]

    hidden = client.get(
        f"/api/v1/directory/organizations/{organization_id}",
        headers=headers(owner_token),
    )
    assert hidden.status_code == 404

    updated = client.put(
        f"/api/v1/organizations/{organization_id}",
        json={
            "is_directory_visible": True,
            "description": None,
            "logo_url": None,
        },
        headers=headers(owner_token),
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["description"] is None
    assert updated.json()["logo_url"] is None

    visible = client.get(
        f"/api/v1/directory/organizations/{organization_id}",
        headers=headers(owner_token),
    )
    assert visible.status_code == 200
    assert visible.json()["name"] == "Public Org"