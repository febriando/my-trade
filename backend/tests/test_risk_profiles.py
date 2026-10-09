import pytest
from httpx import AsyncClient, ASGITransport
from app.main import app
from app.core.config import settings
from app.risk.profiles import (
    RISK_PROFILES,
    get_current_risk_profile,
    apply_risk_profile
)
from app.risk.limits import RiskLimitChecker


def test_risk_profiles_definitions():
    assert "LOW" in RISK_PROFILES
    assert "NORMAL" in RISK_PROFILES
    assert "HIGH" in RISK_PROFILES

    low = RISK_PROFILES["LOW"]
    assert low.max_risk_per_trade_pct == 0.005
    assert low.max_open_positions == 1
    assert low.max_spread_points == 25.0
    assert low.break_even_trigger_usd == 0.75

    high = RISK_PROFILES["HIGH"]
    assert high.max_risk_per_trade_pct == 0.025
    assert high.max_open_positions == 5
    assert high.max_spread_points == 50.0
    assert high.break_even_trigger_usd == 1.50


def test_apply_risk_profile_switch():
    # Switch to LOW
    prof_low = apply_risk_profile("LOW")
    assert prof_low.name == "LOW"
    assert settings.RISK_PROFILE == "LOW"
    assert settings.RISK_MAX_RISK_PER_TRADE_PCT == 0.005
    assert settings.RISK_MAX_OPEN_POSITIONS == 1
    assert settings.RISK_MAX_SPREAD_POINTS == 25.0

    # Under LOW, spread of 30.0 points should be rejected
    err = RiskLimitChecker.check_spread(30.0)
    assert err is not None
    assert "exceeds maximum permissible spread" in err

    # Switch to HIGH
    prof_high = apply_risk_profile("HIGH")
    assert prof_high.name == "HIGH"
    assert settings.RISK_PROFILE == "HIGH"
    assert settings.RISK_MAX_RISK_PER_TRADE_PCT == 0.025
    assert settings.RISK_MAX_OPEN_POSITIONS == 5
    assert settings.RISK_MAX_SPREAD_POINTS == 50.0

    # Under HIGH, spread of 30.0 points should be accepted (no error)
    err_high = RiskLimitChecker.check_spread(30.0)
    assert err_high is None

    # Switch back to NORMAL
    prof_normal = apply_risk_profile("NORMAL")
    assert prof_normal.name == "NORMAL"
    assert settings.RISK_PROFILE == "NORMAL"

    # Invalid mode should raise ValueError
    with pytest.raises(ValueError):
        apply_risk_profile("SUPER_EXTREME")


@pytest.mark.asyncio
async def test_risk_profile_api_endpoints():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. GET /api/v1/risk
        res = await client.get("/api/v1/risk")
        assert res.status_code == 200
        data = res.json()
        assert "risk_profile" in data
        assert "available_profiles" in data
        assert "LOW" in data["available_profiles"]
        assert "HIGH" in data["available_profiles"]

        # 2. Switch to LOW via API
        post_res = await client.post("/api/v1/risk/profile?mode=LOW")
        assert post_res.status_code == 200
        post_data = post_res.json()
        assert post_data["status"] == "SUCCESS"
        assert post_data["profile"]["name"] == "LOW"

        # Verify active profile in subsequent GET
        get_after = await client.get("/api/v1/risk")
        assert get_after.json()["risk_profile"]["name"] == "LOW"

        # Reset back to NORMAL
        reset_res = await client.post("/api/v1/risk/profile?mode=NORMAL")
        assert reset_res.status_code == 200
        assert reset_res.json()["profile"]["name"] == "NORMAL"
