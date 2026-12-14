def test_application_root_is_available(e2e_client):
    response = e2e_client.get("/")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")


def test_application_health_endpoint_is_available(e2e_client):
    response = e2e_client.get("/health")

    assert response.status_code == 200


def test_application_returns_frontend_html(e2e_client):
    response = e2e_client.get("/")

    assert response.status_code == 200
    assert "<html" in response.text.lower()
