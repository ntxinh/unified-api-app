from app.models import App, Connection, ExternalUser, WebhookSubscription


async def test_create_app_row(session):
    app = App(
        name="Acme CRM",
        provider="hubspot",
        client_id="enc-id",
        client_secret="enc-secret",
        scopes=["crm.objects.contacts.read"],
        api_key="key-123",
    )
    session.add(app)
    await session.commit()
    assert app.id is not None
    assert app.is_active is True
    assert app.created_at is not None


async def test_connection_and_subscription(session):
    app = App(
        name="A", provider="hubspot", client_id="x", client_secret="y",
        scopes=["s"], api_key="key-456",
    )
    session.add(app)
    await session.flush()
    user = ExternalUser(app_id=app.id, external_id="user-1")
    session.add(user)
    await session.flush()
    conn = Connection(
        user_id=user.id, app_id=app.id, provider="hubspot",
        access_token="enc-at", refresh_token="enc-rt", scope=["s"],
        provider_user_id="12345",
    )
    session.add(conn)
    await session.flush()
    sub = WebhookSubscription(
        connection_id=conn.id, provider_subscription_id="sub-1", provider="hubspot"
    )
    session.add(sub)
    await session.commit()
    assert sub.id is not None
