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
            if (risk.emergency_stop_engaged) {
                riskEl.textContent = "HALTED";
                riskEl.style.color = "var(--color-danger)";
                killBadge.textContent = "ENGAGED";
                killBadge.className = "badge badge-danger";
            } else {
                riskEl.textContent = "NORMAL";
                riskEl.style.color = "var(--text-primary)";
                killBadge.textContent = "STANDBY";
                killBadge.className = "badge badge-neutral";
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
                    </tr>
                `).join("");
            } else {
                posBody.innerHTML = '<tr><td colspan="9" class="empty-state">No open positions</td></tr>';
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

// Auto-refresh interval (every 2.5s)
updateDashboard();
setInterval(updateDashboard, 2500);
