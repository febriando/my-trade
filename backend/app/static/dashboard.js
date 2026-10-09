// Dashboard Telemetry and Auto-refresh
async function updateDashboard() {
    try {
        // 1. Fetch Account and System Status
        const accRes = await fetch("/api/v1/account");
        if (accRes.ok) {
            const acc = await accRes.json();
            document.getElementById("val-balance").textContent = `$${acc.balance.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
            document.getElementById("val-equity").textContent = `$${acc.equity.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
            
            const fl = acc.floating_profit;
            const flEl = document.getElementById("val-floating");
            flEl.textContent = `${fl >= 0 ? '+' : ''}$${fl.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
            flEl.style.color = fl >= 0 ? "var(--color-success)" : "var(--color-danger)";

            document.getElementById("sub-account-id").textContent = `Account: ${acc.account_id}`;
            document.getElementById("sub-margin").textContent = `Margin: $${acc.margin.toFixed(2)} | Free: $${acc.free_margin.toFixed(2)}`;
            document.getElementById("sub-exposure").textContent = `Exposure: ${acc.total_exposure_lots.toFixed(2)} lots`;

            document.getElementById("lbl-last-hb").textContent = acc.last_heartbeat ? new Date(acc.last_heartbeat).toLocaleTimeString() : "Never";

            const isOnline = acc.mt5_connection === "ONLINE";
            const dot = document.getElementById("dot-indicator");
            const mt5Text = document.getElementById("mt5-status-text");
            dot.className = `dot ${isOnline ? 'online' : 'offline'}`;
            mt5Text.textContent = `MT5: ${acc.mt5_connection}`;
        }

        // 2. Fetch Risk Status
        const riskRes = await fetch("/api/v1/risk");
        if (riskRes.ok) {
            const risk = await riskRes.json();
            const riskEl = document.getElementById("val-risk");
            const killBadge = document.getElementById("lbl-kill");
            const riskDesc = document.getElementById("sub-risk-desc");

            const activeProfile = risk.risk_profile ? risk.risk_profile.name : "NORMAL";
            if (risk.emergency_stop_engaged) {
                riskEl.textContent = "HALTED";
                riskEl.style.color = "var(--color-danger)";
                killBadge.textContent = "ENGAGED";
                killBadge.className = "badge badge-danger";
            } else {
                riskEl.textContent = activeProfile;
                if (activeProfile === "LOW") {
                    riskEl.style.color = "var(--color-success)";
                } else if (activeProfile === "HIGH") {
                    riskEl.style.color = "var(--color-danger)";
                } else {
                    riskEl.style.color = "#3b82f6";
                }
                killBadge.textContent = "STANDBY";
                killBadge.className = "badge badge-neutral";
            }

            if (riskDesc && risk.risk_profile) {
                riskDesc.textContent = `Risk: ${(risk.limits.max_risk_per_trade_pct * 100).toFixed(1)}% | Max Loss: ${(risk.limits.max_daily_loss_pct * 100).toFixed(1)}%`;
            }

            // Update risk events
            const riskBody = document.querySelector("#table-risk tbody");
            document.getElementById("count-risk-events").textContent = risk.recent_breaches.length;
            if (risk.recent_breaches.length > 0) {
                riskBody.innerHTML = risk.recent_breaches.map(b => `
                    <tr>
                        <td>${new Date(b.created_at).toLocaleTimeString()}</td>
                        <td><strong>${b.rule_name}</strong></td>
                        <td><span class="badge badge-${b.severity === 'CRITICAL' ? 'danger' : 'warning'}">${b.severity}</span></td>
                        <td>${b.description}</td>
                    </tr>
                `).join("");
            } else {
                riskBody.innerHTML = '<tr><td colspan="4" class="empty-state">No risk violations recorded</td></tr>';
            }
        }

        // 3. Fetch Positions
        const posRes = await fetch("/api/v1/positions");
        if (posRes.ok) {
            const positions = await posRes.json();
            document.getElementById("count-positions").textContent = positions.length;
            const posBody = document.querySelector("#table-positions tbody");
            if (positions.length > 0) {
                posBody.innerHTML = positions.map(p => `
                    <tr>
                        <td>${p.ticket}</td>
                        <td><strong>${p.symbol}</strong></td>
                        <td><span class="badge badge-${p.side === 'BUY' ? 'success' : 'danger'}">${p.side}</span></td>
                        <td>${p.volume.toFixed(2)}</td>
                        <td>${p.open_price.toFixed(4)}</td>
                        <td>${p.current_price.toFixed(4)}</td>
                        <td>${p.stop_loss ? p.stop_loss.toFixed(4) : '-'}</td>
                        <td>${p.take_profit ? p.take_profit.toFixed(4) : '-'}</td>
                        <td style="color:${p.profit >= 0 ? 'var(--color-success)' : 'var(--color-danger)'}; font-weight:600;">
                            ${p.profit >= 0 ? '+' : ''}${p.profit.toFixed(2)}
                        </td>
                        <td>
                            <div style="display:flex; gap:4px;">
                                <button onclick="triggerBreakEven(${p.ticket})" title="Ratchet SL to Break-Even" style="padding: 3px 7px; font-size: 11px; font-weight: 700; background: #2563eb; color: #fff; border: 1px solid #1d4ed8; border-radius: 3px; cursor: pointer;">BE</button>
                                <button onclick="closePosition(${p.ticket})" style="padding: 3px 7px; font-size: 11px; font-weight: 700; background: #dc2626; color: #fff; border: 1px solid #b91c1c; border-radius: 3px; cursor: pointer;">CLOSE</button>
                            </div>
                        </td>
                    </tr>
                `).join("");
            } else {
                posBody.innerHTML = '<tr><td colspan="10" class="empty-state">No open positions</td></tr>';
            }
        }

        // 4. Fetch Orders
        const ordRes = await fetch("/api/v1/orders?limit=15");
        if (ordRes.ok) {
            const orders = await ordRes.json();
            document.getElementById("count-orders").textContent = orders.length;
            const ordBody = document.querySelector("#table-orders tbody");
            if (orders.length > 0) {
                ordBody.innerHTML = orders.map(o => `
                    <tr>
                        <td>${new Date(o.created_at).toLocaleTimeString()}</td>
                        <td title="${o.idempotency_key}"><code>${o.idempotency_key.substring(0, 16)}...</code></td>
                        <td><strong>${o.symbol}</strong></td>
                        <td><span class="badge badge-${o.side === 'BUY' ? 'success' : 'danger'}">${o.side}</span></td>
                        <td>${o.volume.toFixed(2)}</td>
                        <td><span class="badge badge-${o.status === 'FILLED' ? 'success' : (o.status === 'REJECTED' ? 'danger' : 'neutral')}">${o.status}</span></td>
                        <td>${o.failure_reason || o.comment || '-'}</td>
                    </tr>
                `).join("");
            } else {
                ordBody.innerHTML = '<tr><td colspan="7" class="empty-state">No order history</td></tr>';
            }
        }

        // 5. Fetch Signals
        const sigRes = await fetch("/api/v1/signals?limit=15");
        if (sigRes.ok) {
            const signals = await sigRes.json();
            document.getElementById("count-signals").textContent = signals.length;
            const sigBody = document.querySelector("#table-signals tbody");
            if (signals.length > 0) {
                sigBody.innerHTML = signals.map(s => `
                    <tr>
                        <td>${new Date(s.created_at).toLocaleTimeString()}</td>
                        <td><strong>${s.strategy_name}</strong></td>
                        <td>${s.symbol}</td>
                        <td><span class="badge badge-${s.direction === 'BUY' ? 'success' : 'danger'}">${s.direction}</span></td>
                        <td>${s.entry_price.toFixed(4)}</td>
                        <td>${s.stop_loss.toFixed(4)}</td>
                        <td>${s.take_profit.toFixed(4)}</td>
                        <td><span class="badge badge-${s.status === 'APPROVED' ? 'success' : (s.status === 'REJECTED' ? 'danger' : 'neutral')}">${s.status}</span></td>
                    </tr>
                `).join("");
            } else {
                sigBody.innerHTML = '<tr><td colspan="8" class="empty-state">No signals emitted</td></tr>';
            }
        }

    } catch (err) {
        console.error("Dashboard update failure:", err);
    }
}

// Clock update
setInterval(() => {
    document.getElementById("clock-display").textContent = new Date().toUTCString().replace("GMT", "UTC");
}, 1000);

// Auto-refresh interval (every 1s for real-time profit tracking)
updateDashboard();
setInterval(updateDashboard, 1000);

// Interactive manual test trade trigger
async function triggerTestTrade(side) {
    const btn = document.getElementById(side === 'BUY' ? 'btn-test-buy' : 'btn-test-sell');
    const origText = btn.textContent;
    btn.textContent = "SENDING...";
    btn.disabled = true;
    try {
        const res = await fetch("/api/v1/bridge/test-trade", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ symbol: "XAUUSD", side: side })
        });
        const data = await res.json();
        if (data.status === "ORDER_CREATED") {
            alert(`Order Created & Queued for MT5!\nSide: ${data.side}\nVolume: ${data.volume} lots\nSL: ${data.stop_loss}\nTP: ${data.take_profit}`);
        } else {
            alert(`Order Rejected by Risk Engine!\nStatus: ${data.status}\nReasons: ${data.risk_result?.rejection_reasons?.join("\n")}`);
        }
        await updateDashboard();
    } catch (e) {
        alert("Error sending test trade: " + e.message);
    } finally {
        btn.textContent = origText;
        btn.disabled = false;
    }
}

// Close single position by ticket
async function closePosition(ticket) {
    if (!confirm(`Confirm close for position ticket #${ticket}?`)) return;
    try {
        const res = await fetch(`/api/v1/positions/${ticket}/close`, { method: "POST" });
        const data = await res.json();
        if (res.ok) {
            alert(`Close order dispatched for ticket #${ticket}! MT5 is executing close.`);
        } else {
            alert(`Failed to close position: ${data.detail || data.message}`);
        }
        await updateDashboard();
    } catch (e) {
        alert("Error closing position: " + e.message);
    }
}

// Emergency close all positions
async function closeAllPositions() {
    if (!confirm("Are you sure you want to CLOSE ALL open positions?")) return;
    try {
        const res = await fetch("/api/v1/positions/close-all", { method: "POST" });
        const data = await res.json();
        if (res.ok) {
            alert(`Emergency close dispatched for ${data.count} position(s)!`);
        } else {
            alert(`Failed to close positions: ${data.detail || data.message}`);
        }
        await updateDashboard();
    } catch (e) {
        alert("Error closing positions: " + e.message);
    }
}

// Trigger manual Break-Even lock
async function triggerBreakEven(ticket) {
    if (!confirm(`Ratchet Stop Loss to Break-Even for ticket #${ticket}?`)) return;
    try {
        const res = await fetch(`/api/v1/positions/${ticket}/break-even`, { method: "POST" });
        const data = await res.json();
        if (res.ok) {
            alert(data.message || `Break-Even queued for ticket #${ticket}`);
        } else {
            alert("Break-Even failed: " + (data.detail || JSON.stringify(data)));
        }
        await updateDashboard();
    } catch (e) {
        alert("Error requesting Break-Even: " + e.message);
    }
}

// Switch risk profile mode (LOW, NORMAL, HIGH)
async function switchRiskMode(mode) {
    if (!confirm(`Switch risk profile to ${mode}?`)) return;
    try {
        const res = await fetch(`/api/v1/risk/profile?mode=${mode}`, { method: "POST" });
        const data = await res.json();
        if (res.ok) {
            alert(`Risk profile switched to ${data.profile.label}`);
        } else {
            alert("Failed to switch risk profile: " + (data.detail || data.message));
        }
        await updateDashboard();
    } catch (e) {
        alert("Error switching risk mode: " + e.message);
    }
}


