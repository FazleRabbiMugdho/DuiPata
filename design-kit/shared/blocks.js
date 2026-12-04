/* Domain blocks (cards C1-C16) as HTML strings, reused by 04-cards and 07-screens.
   Numbers come from the statement (section cited in each card). Anything else is marked "sample". */
(function () {
  "use strict";
  var U = window.KITUI, I = U.icon, S = U.svg, e = U.esc;
  var SAMPLE = '<span class="sample" title="Shaped like the fixtures; not a statement number">sample</span>';
  var CHECK = '<path d="M5 12.5l4.5 4.5L19 7.5"/>', DOT = '<circle cx="12" cy="12" r="3" fill="currentColor"/>', HOLD = '<path d="M7 3h10M7 21h10M8 3v3.5l4 5.5-4 5.5V21M16 3v3.5L12 12l4 5.5V21"/>';
  function h(title, iconId, chips) { return '<div class="card-h"><h4>' + (iconId ? I(iconId) : "") + e(title) + "</h4>" + (chips || "") + "</div>"; }
  function src(cite) { return '<p class="meaning">Source: ' + cite + "</p>"; }

  var B = {};

  B.C1 = function () {
    var rows = [
      ["Raw dashboard rate", "payments-api, all traffic", "100%", "14.2%", "", ""],
      ["− canary route", "removed 4,080 requests (13.6% of traffic, all failing)", "14.2%", "0.7%", "removed", ""],
      ["− mesh rate limiter (429)", "removed 0 requests", "0.7%", "0.7%", "", ""],
      ["− retried attempts", "removed 0 attempts", "0.7%", "0.7%", "", ""],
      ["Edge SLI (user-visible)", "181 of 25,920 requests failed", "", "0.7%", "", "final"]
    ];
    var max = 14.2;
    var body = rows.map(function (r) {
      var v = parseFloat(r[3]);
      return '<div class="wf-row ' + r[5] + '"><div class="lbl"><b>' + e(r[0]) + "</b><span>" + e(r[1]) + '</span></div><div class="wf-bar ' + r[4] + '" aria-hidden="true"><i style="--w:' + (v / max * 100).toFixed(1) + '%;--c:' + (r[5] ? "var(--brand)" : "var(--sev-1)") + '"></i></div><div class="wf-val">' + r[3] + "</div></div>";
    }).join("");
    return '<div class="card">' + h("Is the SLO really burning?", "I23", U.src("rule", "rule decided: 3 exclusions")) +
      '<div class="wf" role="img" aria-label="Raw error rate 14.2 percent; canary exclusion removes 4,080 requests; edge SLI 0.7 percent">' + body + "</div>" +
      '<p class="why"><b>Answer:</b> the dashboard says 14.2%; users see 0.7%. 7× burn, below the 14.4× page tier. Canary is reported separately as unhealthy.</p>' +
      '<p class="meaning">SLI: share of user-visible requests that succeeded, measured at gateway-edge. Errata §17 #1: with corrected counts the edge rate is 0.07% (18 of 25,758).</p>' + src("§2 D1, App. A.3 and A.5 (scenario B)") + "</div>";
  };

  B.C2 = function () {
    var tiers = [["1", "1h", "5m", "14.4×", 142, 142, true], ["2", "6h", "30m", "6×", 142, 142, true], ["3", "1d", "2h", "3×", 142, 142, true], ["4", "3d", "6h", "1×", 142, 142, true]];
    var FIRE = S('<path d="M12 4l9 16H3z" fill="currentColor"/>');
    var rows = tiers.map(function (t) {
      return "<tr><td>Tier " + t[0] + '</td><td class="n">' + t[3] + '</td><td class="n">' + t[1] + " · " + t[4] + '×<span class="wbar"><i style="--w:100%"></i></span></td><td class="n">' + t[2] + " · " + t[5] + '×<span class="wbar"><i style="--w:100%"></i></span></td><td>' + (t[6] ? '<span class="fires">' + FIRE + "fires</span>" : '<span class="quiet">quiet</span>') + "</td></tr>";
    }).join("");
    return '<div class="card">' + h("Two-window burn ladder", "I24", U.ev("measured")) +
      '<div style="overflow-x:auto"><table class="ladder"><thead><tr><th>Tier</th><th>Threshold</th><th>Long window</th><th>Short window</th><th>Decision</th></tr></thead><tbody>' + rows + "</tbody></table></div>" +
      '<div class="single"><b class="num">142×</b><span>single 5-minute window, shown for comparison only. It never pages on its own.</span></div>' +
      '<p class="meaning">Burn rate: how many times faster than allowed the 30-day budget is being spent (0.142 ÷ 0.001 = 142). A tier fires only when its long and short windows both exceed the threshold.</p>' +
      '<p class="meaning">Assumption shown to judges: the 14.2% rate held across each long window (App. C). If the prior 55 minutes were clean, the 1h burn is 11.8× and tier 1 does not fire (§17 #5).</p>' + src("§16 FAQ ladder, App. C, scenario A") + "</div>";
  };

  B.C3 = function () {
    return '<div class="card">' + h("Attributed cause", "I1", U.src("ai") + U.src("rule", "rule verified")) +
      '<div><div class="attr-obj">DestinationRule/ledger-service</div><div class="attr-field">trafficPolicy.connectionPool.tcp.maxConnections</div></div>' +
      '<div class="delta" aria-label="changed from 200 to 20"><span class="old">200</span>' + S('<path d="M4 12h16M14 6l6 6-6 6"/>') + '<span class="new">20</span></div>' +
      '<dl class="who"><div><dt>Change event</dt><dd>commit a41f9c2</dd></div><div><dt>Author</dt><dd>farhana.akter@kolapata.example</dd></div><div><dt>Committed</dt><dd>02:01 BST</dd></div><div><dt>Age at decision</dt><dd>4 min</dd></div></dl>' +
      '<p class="why"><b>Mechanism:</b> payments-api\'s sidecar refuses calls to ledger-service once 20 connections are open (503, flag UO). ledger-service itself is healthy.</p>' +
      '<p class="meaning">Commit message: "hotfix: cap ledger upstream connections during freeze". Commit, merge and sync times are stored separately (§17 #10).</p>' + src("§2, §10 worked record, §13 A") + "</div>";
  };

  B.C4 = function () {
    return '<div class="card">' + h("Evidence", "I25", U.ev("measured")) +
      '<ul class="evl">' +
      "<li>" + I("I10") + '<div><span class="k">Metric series</span><code>envoy_cluster_upstream_rq_pending_overflow{cluster="outbound|8080||ledger-service.payments.svc.cluster.local", workload="payments-api"}</code></div><a href="#">Open series</a></li>' +
      "<li>" + I("I11") + '<div><span class="k">Log line · payments-api · 02:04:01 BST</span><code>upstream connect error or disconnect/reset before headers. reset reason: overflow</code></div><a href="#">Open log</a></li>' +
      "<li>" + I("I12") + '<div><span class="k">Trace span · CLIENT · payments-api → ledger-service</span><code>http.response.status_code=503 · response_flags=UO</code></div><a href="#">Open trace</a></li>' +
      "<li>" + I("I13") + '<div><span class="k">Change event</span><code>a41f9c2 · infra/mesh · destinationrules/ledger-service.yaml</code></div><a href="#">Open diff</a></li>' +
      "</ul>" +
      '<p class="meaning">A cause is only claimed with at least one metric, one log line and one span. Here the ledger-service SERVER span is missing on failing traces, which is itself evidence that the caller refused the call (§17 #8).</p>' + src("§5 R2, §7, App. A") + "</div>";
  };

  B.C5 = function () {
    var X = I("I20");
    return '<div class="card">' + h("Ruled out", "I20", U.src("rule")) +
      '<ul class="ro">' +
      "<li>" + X + "<div><b>ledger-service pod failure</b><span>All 8 replicas Ready, no restarts in the window.</span></div></li>" +
      "<li>" + X + "<div><b>Client-side timeout</b><span>p99 latency 380 ms, no deadline breach in traces (a timeout would be 504 UT).</span></div></li>" +
      "<li>" + X + "<div><b>payments-api is broken</b><span>All 6 pods Running and Ready. It is the caller that reports the 503, not the cause. Restarting it does not help.</span></div></li>" +
      "<li>" + X + "<div><b>fx-rates-cache</b><span>Near-identical name, but off the edge path and no matching flags. Matched by identity, not name.</span></div></li>" +
      "</ul>" + src("§12 worked request, §2, §3") + "</div>";
  };

  B.C6 = function () {
    var map = '<svg class="map" viewBox="0 0 460 210" role="img" aria-label="Edge path: gateway-edge to payments-api to ledger-service, kyc-service and fx-rates-service. ledger-service holds the constrained pool. fx-rates-cache, settlement-service and notification-service are off the edge path.">' +
      '<path class="edge hit" d="M98 105h40"/><path class="edge hit" d="M232 105c30 0 30-70 62-70"/><path class="edge" d="M232 105h62"/><path class="edge" d="M232 105c30 0 30 70 62 70"/>' +
      '<g class="node hit"><rect x="8" y="88" width="90" height="34" rx="6"/><text x="16" y="109">gateway-edge</text></g>' +
      '<g class="node hit"><rect x="138" y="88" width="94" height="34" rx="6"/><text x="146" y="109">payments-api</text></g>' +
      '<g class="node hit cause"><rect x="294" y="18" width="110" height="34" rx="6"/><text x="302" y="39">ledger-service</text></g>' +
      '<g class="node"><rect x="294" y="88" width="110" height="34" rx="6"/><text x="302" y="109">kyc-service</text></g>' +
      '<g class="node"><rect x="294" y="158" width="122" height="34" rx="6"/><text x="302" y="179">fx-rates-service</text></g>' +
      '<g class="node off"><rect x="8" y="158" width="122" height="34" rx="6"/><text x="16" y="179">fx-rates-cache</text></g>' +
      '<g class="node off"><rect x="8" y="18" width="128" height="34" rx="6"/><text x="16" y="39">settlement-service</text></g>' +
      '<g class="node off"><rect x="152" y="158" width="130" height="34" rx="6"/><text x="160" y="179">notification-service</text></g></svg>';
    return '<div class="card blast">' + h("Blast radius", "I3", U.sev("SEV-1")) + map +
      '<div class="split"><div>User-visible (edge path)<b>gateway-edge → payments-api → ledger-service</b></div><div>Internal only<b>none affected</b></div></div>' +
      '<p class="why"><b>Severity reason:</b> user-visible request failures at the edge, 142× burn, above the page threshold. Report count did not set this.</p>' +
      '<p class="meaning">Dashed outline: the constrained object sits here. Dotted boxes: off the edge path, so they never count toward the user-visible SLI.</p>' + src("§3 edge path, severity table, §8") + "</div>";
  };

  B.C7 = function () {
    var G = [
      ["hold", "Human-recency", "farhana.akter changed this object 4 min ago (limit 30 min)", "needs approval", HOLD],
      ["unreached", "Emergency pattern", "^EMERGENCY- from config", "not reached", DOT],
      ["unreached", "Self-heal ownership + sync window", "argocd on infra/mesh", "not reached", DOT],
      ["unreached", "Idempotency", "key revert-ledger-maxconn", "not reached", DOT],
      ["unreached", "Blast radius", "1 edge-path object", "not reached", DOT],
      ["unreached", "Autonomy level", "incident at L1; roll_back needs L2", "not reached", DOT]
    ];
    return '<div class="card">' + h("Safety chain", "I18", U.src("rule", "rule decided")) +
      '<ol class="chain">' + G.map(function (g) { return '<li class="' + g[0] + '"><span class="dot">' + S(g[4]) + "</span><div><b>" + e(g[1]) + '</b><span class="d">' + e(g[2]) + '</span></div><span class="res">' + e(g[3]) + "</span></li>"; }).join("") + "</ol>" +
      '<p class="why"><b>Outcome:</b> roll_back is proposed, not executed. The first guard that holds stops the chain and names itself.</p>' +
      '<p class="meaning">Order is fixed by §19. The model cannot skip a guard or raise the autonomy level (§20).</p>' + src("§19 Chain of Responsibility, FAQ auto-revert") + "</div>";
  };

  B.C8 = function () {
    var rungs = ["retry", "refresh", "circuit-break route", "shed load", "revert PR", "roll_back", "escalate"];
    return '<div class="card">' + h("Plan step 2 of 3", "I27", U.src("ai") + U.ev("simulated")) +
      '<div class="rungs" aria-label="Recovery ladder, current rung roll_back">' + rungs.map(function (r) { return '<span class="' + (r === "roll_back" ? "on" : "") + '">' + r + "</span>"; }).join("") + "</div>" +
      '<p class="attr-field" style="color:var(--ink)">roll_back DestinationRule/ledger-service maxConnections 20 → 200</p>' +
      '<div class="facts"><div class="fact">Idempotency<b>idempotent</b></div><div class="fact">Reversibility<b>reversible (20 ↔ 200)</b></div><div class="fact">Requires approval<b>yes: human-recency</b></div><div class="fact">Idempotency key<b class="num">revert-ledger-maxconn</b></div></div>' +
      '<p class="meaning">Ladder level: position on the ordered recovery ladder, from retry through escalate. Simulated: this records a demo action; it does not touch a real cluster (§3).</p>' + src("§10 plan record, §12, App. D") + "</div>";
  };

  B.C9 = function () {
    return '<div class="card appr">' + h("Approval needed", "I19", U.state("AWAITING_APPROVAL")) +
      '<div class="act"><span class="k">plan_id</span> PLAN-009<br><span class="k">action</span> roll_back<br><span class="k">target</span> DestinationRule/ledger-service<br><span class="k">args</span> maxConnections: 20 → 200<br><span class="k">idempotency_key</span> revert-ledger-maxconn</div>' +
      '<p class="why">Approver role: <b>platform engineer</b>. You approve this exact action with these exact arguments.</p>' +
      '<div class="timer"><span>Escalates in</span><span class="track" aria-hidden="true"><i></i></span><span class="num">06:12</span></div>' +
      '<div class="btns"><button class="btn primary" type="button">' + I("I19") + "Approve exactly this</button><button class=\"btn\" type=\"button\">Edit arguments</button><button class=\"btn danger\" type=\"button\">Reject</button></div>" +
      '<p class="meaning">On timeout the request escalates. It never approves itself. An edit is stored as a correction.</p>' + src("§12 worked request, §20; timeout 10 min from starter/config/agent.example.yaml") + "</div>";
  };

  B.C10 = function () {
    var R = [
      ["409 · APPROVAL_MISSING", "Approval not granted", "roll_back needs a platform engineer's approval. Incident stays in AWAITING_APPROVAL.", "Ask the platform engineer to approve, or reject the plan."],
      ["409 · INVALID_TRANSITION", "Wrong state for this action", "Closure was requested while the incident is in VERIFYING. Nothing changed.", "Wait for the indicator to recover, then record verification."],
      ["409 · RECENT_HUMAN_CHANGE", "A human changed it recently", "farhana.akter changed DestinationRule/ledger-service at 02:01 BST, 4 min ago. Incident left in PLANNING.", "Review with the author, or approve the revert as a human."]
    ];
    return '<div class="card">' + h("Three refusals, three remedies", "I20", U.src("refused")) +
      '<div class="refusals">' + R.map(function (r) { return '<div class="refusal"><span class="code">' + r[0] + "</span><h5>" + e(r[1]) + "</h5><p>" + e(r[2]) + '</p><p class="fix"><b>Fix:</b> ' + e(r[3]) + "</p></div>"; }).join("") + "</div>" +
      '<p class="meaning">Same status code, different failures. Each names what happened, which rule applied, the state left in, and how to proceed. Error codes are an assumption; §12 fixes the meaning, not the names.</p>' + src("§12 predictable errors") + "</div>";
  };

  B.C11 = function () {
    var W = I("I30").replace("<svg", "<svg"), M = S('<path d="M12 3l9 9-9 9-9-9z"/><path d="M12 8v5M12 16v.2"/>');
    return '<div class="card">' + h("Not enough evidence to name a cause", "I25", U.state("NEEDS_REVIEW") + U.sev("UNATTRIBUTED")) +
      '<ul class="missing">' +
      "<li>" + M + "<div>Trace spans<span>Sampled out for the incident window. No span can confirm the caller or callee.</span></div></li>" +
      "<li>" + M + "<div>Change history<span>infra/mesh history was rewritten (force-push). The change event cannot be identified.</span></div></li>" +
      "<li>" + M + "<div>Metrics at the change time<span>Scrape gap covers the minutes around the suspected change.</span></div></li>" +
      "</ul>" +
      '<p class="ask"><b>One question for you:</b> did anyone change ledger-service connection limits outside Git between 01:25 and 01:40 BST?</p>' +
      '<p class="meaning">The platform declines rather than naming the nearest service it recognises. Observations stay available for manual review.</p>' + src("§5 R2 decline, §21 scenario P") + "</div>";
  };

  B.C12 = function () {
    var tick = function (lefts) { return lefts.map(function (l) { return '<i style="left:' + l + '%"></i>'; }).join(""); };
    return '<div class="card">' + h("Two controllers contend for one object", "I17", U.src("refused") + U.state("ESCALATED")) +
      '<div class="lanes" role="img" aria-label="Platform applies an out-of-band change; argocd self-heal reverts it within 30 seconds; error rate flaps">' +
      '<div class="lane us"><span>platform action</span><div class="tl">' + tick([6, 30, 58]) + "</div></div>" +
      '<div class="lane them"><span>argocd self-heal</span><div class="tl">' + tick([16, 44, 78]) + "</div></div>" +
      '<div class="lane err"><span>edge error rate</span><div class="tl"><svg viewBox="0 0 100 26" preserveAspectRatio="none"><path d="M0 4h6v18h10V4h14v18h14V4h14v18h20V4h22"/></svg></div></div></div>' +
      '<p class="why"><b>Refused:</b> argocd has self-heal on <code>infra/mesh</code> and reverts any out-of-band change within 30 s. Git still holds 20, so the fix flaps between about 0.7% and 14%. Path that does not fight: a revert commit in Git.</p>' +
      '<p class="meaning">Evidence: argocd_app_sync_total{initiated_by="self-heal"} rising, and the controller log "self-heal: live state differs from Git, syncing".</p>' + src("§2 D3, §13 G, §17 #9") + "</div>";
  };

  B.C13 = function () {
    return '<div class="card">' + h("Error budget consumed", "I24", U.ev("measured")) +
      '<div style="display:flex;align-items:baseline;gap:10px;flex-wrap:wrap"><span class="bignum">1.64%</span><span class="meaning">of the 30-day budget in 5 minutes</span></div>' +
      '<div class="budget-bar" role="img" aria-label="This incident used 1.64 percent; 22 minutes of wrong-service restarts would use about 7 percent"><i class="inc" style="--i:1.64%"></i><i class="wrong" style="--wr:5.6%"></i></div>' +
      '<div class="legend"><span><i style="background:var(--sev-1)"></i>this incident: 4,260 of 259,200 allowed failures</span><span><i style="background:var(--sev-2)"></i>22 min restarting the wrong service: about 7% (§17 #11)</span></div>' +
      '<p class="meaning">Error budget: failures the 99.9% objective permits in 30 days. 100 rps × 30 days ≈ 259,200,000 requests × 0.1% = 259,200.</p>' + src("App. C worked calculation, §9 closure") + "</div>";
  };

  B.C14 = function () {
    return '<div class="card">' + h("Agent step 4 · attribution", "I29", U.src("ai") + SAMPLE) +
      '<dl class="traj"><dt>Tool</dt><dd>list_changes</dd><dt>Arguments</dt><dd>{"start":"01:30","end":"02:05","sources":["git","gitops","k8s_audit","feature_flag"]}</dd>' +
      "<dt>Input digest</dt><dd>sha256:9c1e…4b07</dd><dt>Result</dt><dd>6 change events; 1 touches DestinationRule/ledger-service</dd>" +
      "<dt>Reasoning</dt><dd style=\"font-family:var(--font-ui)\">Pool field changed 4 min before onset; flags are UO at reporter=source.</dd>" +
      '<dt>Guardrails</dt><dd><span class="guardlist">' + U.src("rule", "schema ok") + U.src("rule", "evidence IDs exist") + U.src("rule", "tool allowlisted") + "</span></dd>" +
      "<dt>Duration</dt><dd>1.8 s</dd><dt>Tokens</dt><dd>1,942 in · 311 out</dd></dl>" +
      '<p class="meaning">No confidence number is shown, ever. The model is judged by what it cites and what code accepted.</p>' + src("§20 R15 trajectory fields") + "</div>";
  };

  B.C15 = function () {
    return '<div class="card">' + h("Audit event", "I28", U.src("rule")) +
      '<div class="audit"><time>02:09:14<br>BST</time><div><span class="ev-name">action_replayed</span> · ACT-003 · actor <b>sre-demo</b> (on-call SRE)' +
      '<div class="ba"><div><span>Original outcome</span>applied 02:08:51, maxConnections 20 → 200</div><div><span>This submission</span>same key revert-ledger-maxconn: no second effect</div></div></div></div>' +
      '<p class="meaning">Replay returns the original outcome with HTTP 200 and is recorded, not silently dropped. ' + SAMPLE + " times</p>" + src("§9 history fields, §12 replay row") + "</div>";
  };

  B.C16 = function () {
    return '<div class="card">' + h("INC-004 · payments-api 503s", "I23", U.sev("SEV-1") + U.state("AWAITING_APPROVAL")) +
      '<div class="quad">' +
      "<div><h5>" + I("I23") + "Burning</h5><p>Edge SLI 85.8% vs 99.9% objective. 142× burn on both windows.</p></div>" +
      "<div><h5>" + I("I1") + "Broken</h5><p><code>DestinationRule/ledger-service</code> maxConnections 200 → 20, a41f9c2.</p></div>" +
      "<div><h5>" + I("I19") + "Next</h5><p>Platform engineer approves the revert (human changed it 4 min ago).</p></div>" +
      "<div><h5>" + I("I18") + "Handled</h5><p>Restart of payments-api not proposed: it is the caller, not the cause.</p></div>" +
      "</div>" + src("§1 why it matters, §2, §12 INC-004") + "</div>";
  };

  window.BLOCKS = B;
})();
