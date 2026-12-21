from tests.test_organizations import auth_header, get_token


def test_notification_flow(client):
    token = get_token(client)

    create_response = client.get(
        "/api/v1/notifications/",
        headers=auth_header(token),
    )

    assert create_response.status_code == 200
    assert create_response.json() == []
