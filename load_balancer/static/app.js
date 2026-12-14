// Dashboard State and Frontend Controller
let currentAlgorithm = "round_robin";
let distributionChart = null;
let latencyChart = null;
let isLoadTesting = false;

const ALGO_DESCRIPTIONS = {
    "round_robin": "ℹ️ <strong>Round Robin:</strong> Сұраныстар әрбір белсенді серверге кезекпен теңдей бөлінеді. Бірдей сипаттағы серверлер мен жылдам I/O сұраныстар үшін стандартты.",
    "weighted_round_robin": "ℹ️ <strong>Weighted Round Robin:</strong> Серверлер қуатына (Салмағына) сай бөлінеді (Server-1: 1x, Server-2: 2x, Server-3: 3x). Қуаттылығы әртүрлі бұлттық инстанстар үшін оңтайлы.",
    "least_connections": "ℹ️ <strong>Least Connections:</strong> Сұраныс осы сәтте ең аз белсенді байланысы бар серверге бағытталады. Ұзақ орындалатын сұраныстар кезінде серверлерді теңгерімде ұстайды.",
    "random": "ℹ️ <strong>Random:</strong> Әрбір сұраныс кездейсоқ сау түйінге жіберіледі. Жоғары сұраныс ағынында теңдестіру біртекті таралады.",
    "ip_hash": "ℹ️ <strong>IP Hash (Sticky Sessions):</strong> Пайдаланушының IP мекенжайы бойынша белгілі бір серверге бекітіледі. Сессияны сақтау қажет болған жағдайда қолданылады."
};

// Инициализация
document.addEventListener("DOMContentLoaded", () => {
    initCharts();
    fetchStats();
    setInterval(fetchStats, 1000);
});

// Chart.js графиктерін баптау
function initCharts() {
    const ctxDist = document.getElementById("distributionChart").getContext("2d");
    distributionChart = new Chart(ctxDist, {
        type: "doughnut",
        data: {
            labels: ["Server-1", "Server-2", "Server-3"],
            datasets: [{
                data: [0, 0, 0],
                backgroundColor: ["#293bd9", "#087454", "#7042bb"],
                borderColor: "#18223c",
                borderWidth: 2
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: { position: "bottom", labels: { color: "#94a3b8" } }
            }
        }
    });

    const ctxLat = document.getElementById("latencyChart").getContext("2d");
    latencyChart = new Chart(ctxLat, {
        type: "bar",
        data: {
            labels: ["Server-1", "Server-2", "Server-3"],
            datasets: [{
                label: "Орташа кідіріс (ms)",
                data: [0, 0, 0],
                backgroundColor: ["#293bd9", "#087454", "#7042bb"],
                borderRadius: 6
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            scales: {
                y: {
                    beginAtZero: true,
                    ticks: { color: "#94a3b8" },
                    grid: { color: "#263554" }
                },
                x: {
                    ticks: { color: "#94a3b8" },
                    grid: { display: false }
                }
            },
            plugins: {
                legend: { display: false }
            }
        }
    });
}

// Статистиканы жүктеу
async function fetchStats() {
    try {
        const res = await fetch("/lb/stats");
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();

        const stats = data.system_stats;
        document.getElementById("clientErrors").textContent = stats.total_proxied_errors;
        document.getElementById("upstreamAttempts").textContent = stats.upstream_attempts;
        document.getElementById("failoverCount").textContent = stats.failover_count;
        document.getElementById("recentP95").textContent = `${data.recent_p95_ms} ms`;
        const eventBox = document.getElementById("clusterEvents");
        const eventLines = (data.events || []).slice(0, 5).map(event => {
            const line = document.createElement("p");
            line.textContent = `${new Date(event.timestamp * 1000).toLocaleTimeString()} · ${event.node} · ${event.status} · ${event.reason}`;
            return line;
        });
        eventBox.replaceChildren(...(eventLines.length ? eventLines : ["Кластер оқиғалары әлі тіркелген жоқ."]));
        // Негізгі индикаторларды жаңарту
        currentAlgorithm = data.algorithm;
        document.querySelectorAll("[data-algo]").forEach(button => {
            const selected = button.dataset.algo === currentAlgorithm;
            button.classList.toggle("active", selected);
            button.setAttribute("aria-pressed", String(selected));
        });
        document.getElementById("algoExplanation").innerHTML = ALGO_DESCRIPTIONS[currentAlgorithm] || "";
        document.getElementById("currentAlgoBadge").innerText = currentAlgorithm.toUpperCase();
        document.getElementById("globalTotalReqs").innerText = data.system_stats.total_proxied_requests;
        
        const clusterStatusText = document.getElementById("clusterStatusText");
        clusterStatusText.innerText = `${data.healthy_backends === 0 ? "OFFLINE" : data.healthy_backends < data.total_backends ? "DEGRADED" : "ONLINE"} (${data.healthy_backends}/${data.total_backends})`;
        clusterStatusText.dataset.state = data.healthy_backends === data.total_backends ? "online" : "warning";

        // Түйіндерді көрсету
        renderNodes(data.backends);

        // Графиктерді жаңарту
        const names = data.backends.map(b => b.name.split(" ")[0]);
        const requests = data.backends.map(b => b.total_requests);
        const latencies = data.backends.map(b => b.avg_latency_ms);

        distributionChart.data.labels = names;
        distributionChart.data.datasets[0].data = requests;
        distributionChart.update();

        latencyChart.data.labels = names;
        latencyChart.data.datasets[0].data = latencies;
        latencyChart.update();

        // Redis кэш және Дерекқор көрсеткіштерін жаңарту
        if (data.cache) {
            const hitRatio = data.cache.hit_ratio_percent || 0;
            const hitRatioEl = document.getElementById("cacheHitRatioVal");
            const hitRatioBar = document.getElementById("cacheHitRatioBar");
            if (hitRatioEl) hitRatioEl.innerText = `${hitRatio}%`;
            if (hitRatioBar) hitRatioBar.style.width = `${Math.min(100, hitRatio)}%`;

            const hitMissEl = document.getElementById("cacheHitMissVal");
            if (hitMissEl) hitMissEl.innerText = `${data.cache.hits} / ${data.cache.misses}`;
            const hitsEl = document.getElementById("cacheHitsCount");
            if (hitsEl) hitsEl.innerText = data.cache.hits;
            const missesEl = document.getElementById("cacheMissesCount");
            if (missesEl) missesEl.innerText = data.cache.misses;

            const keysEl = document.getElementById("cachedKeysCount");
            if (keysEl) keysEl.innerText = data.cache.cached_keys_count || 0;

            const redisBadge = document.getElementById("redisStatusBadge");
            if (redisBadge) {
                redisBadge.innerText = data.cache.status === "connected"
                    ? `${data.cache.implementation || "Redis"} ONLINE`
                    : "CACHE UNAVAILABLE · DB fallback";
            }
        }

        if (data.database) {
            document.querySelectorAll("[data-db-engine]").forEach(el => el.textContent = data.database.engine);
            const ordersEl = document.getElementById("dbOrdersCount");
            if (ordersEl) ordersEl.innerText = data.database.total_orders || 0;
            const sizeEl = document.getElementById("dbSizeVal");
            if (sizeEl) sizeEl.innerText = `${data.database.size_kb || 0} KB`;
        }

    } catch (e) {
        const status = document.getElementById("clusterStatusText");
        status.textContent = "Байланыс жоқ";
        status.dataset.state = "warning";
        console.error("Статистика алу қатесі:", e);
    }
}

// Сервер карталарын render жасау
function renderNodes(backends) {
    const container = document.getElementById("nodesContainer");
    container.innerHTML = "";

    backends.forEach((node, idx) => {
        const card = document.createElement("div");
        const statusClass = !node.is_healthy ? "unhealthy" : (node.avg_latency_ms > 200 ? "slow" : "healthy");
        card.className = `node-card ${statusClass}`;

        const badgeHtml = !node.is_healthy
            ? `<span class="node-badge badge-unhealthy">OFFLINE (АҚАУЛЫ)</span>`
            : (node.avg_latency_ms > 200 
                ? `<span class="node-badge badge-slow">SLOW (КІДІРІС)</span>` 
                : `<span class="node-badge badge-healthy">ONLINE</span>`);

        card.innerHTML = `
            <div class="node-top">
                <div>
                    <div class="node-title">${node.name}</div>
                    <div class="node-url">${node.url} (Weight: ${node.weight})</div>
                </div>
                ${badgeHtml}
            </div>

            <div class="node-stats">
                <div class="ns-item">
                    <div class="ns-label">Өңделген сұраныс:</div>
                    <div class="ns-value">${node.total_requests}</div>
                </div>
                <div class="ns-item">
                    <div class="ns-label">Белсенді байланыс:</div>
                    <div class="ns-value">${node.active_connections}</div>
                </div>
                <div class="ns-item">
                    <div class="ns-label">Орташа кідіріс:</div>
                    <div class="ns-value">${node.avg_latency_ms} ms</div>
                </div>
                <div class="ns-item">
                    <div class="ns-label">Соңғы сұраныс:</div>
                    <div class="ns-value">${node.last_latency_ms} ms</div>
                </div>
            </div>

            <div class="node-chaos-actions">
                <button class="btn-chaos" onclick="setChaos(${idx}, 'normal')">Қалыпты</button>
                <button class="btn-chaos slow" onclick="setChaos(${idx}, 'slow')">Бәсеңдету</button>
                <button class="btn-chaos kill" onclick="setChaos(${idx}, 'dead')">Өшіру (503)</button>
            </div>
        `;
        container.appendChild(card);
    });
}

// Балансировка алгоритмін ауыстыру
async function setAlgorithm(algo) {
    try {
        const res = await fetch("/lb/algorithm", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ algorithm: algo })
        });
        if (res.ok) {
            currentAlgorithm = algo;
            updateAlgorithmUI(algo);
            fetchStats();
        }
    } catch (e) {
        alert("Алгоритмді өзгерту сәтсіз: " + e);
    }
}

// UI батырмалары мен түсіндірмені синхрондау
function updateAlgorithmUI(algo) {
    document.querySelectorAll(".btn-algo").forEach(b => {
        if (b.getAttribute("data-algo") === algo) {
            b.classList.add("active");
        } else {
            b.classList.remove("active");
        }
    });
    const explanationEl = document.getElementById("algoExplanation");
    if (explanationEl) {
        explanationEl.innerHTML = ALGO_DESCRIPTIONS[algo] || "";
    }
    const badgeEl = document.getElementById("currentAlgoBadge");
    if (badgeEl) {
        badgeEl.innerText = algo.toUpperCase();
    }
}

// Chaos орнату
async function setChaos(serverIndex, status) {
    try {
        const res = await fetch("/lb/chaos", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                server_index: serverIndex,
                status: status,
                extra_delay_s: status === 'slow' ? 0.4 : 0.0,
                failure_rate: status === 'failing' ? 0.7 : 0.0
            })
        });
        if (!res.ok) throw new Error("Chaos request rejected: " + res.status);
        const nodeName = `Server-${serverIndex + 1}`;
        if (status === 'dead') {
            showToast(`⚠️ ${nodeName} өшірілді (DEAD / 503)`, false);
        } else if (status === 'slow') {
            showToast(`⏳ ${nodeName} бәсеңдетілді (+400ms кідіріс)`, false);
        } else {
            showToast(`✅ ${nodeName} қалыпты күйге келтірілді`, true);
        }
        await fetchStats();
    } catch (e) {
        console.error("Chaos қатесі:", e);
        showToast("Қате орын алды: " + e, false);
    }
}

// Барлық серверлерді қалпына келтіру
async function resetAllChaos() {
    try {
        const res = await fetch("/lb/chaos/reset_all", { method: "POST" });
        if (res.ok) {
            showToast("✅ Барлық серверлер қалыпты режимге қайтарылды!", true);
            await fetchStats();
        }
    } catch (e) {
        console.error("Reset қатесі:", e);
        showToast("Қалпына келтіру қатесі: " + e, false);
    }
}

// Жүктемелік тестілеуді орындау (In-Browser Concurrent Stress Tester)
async function startLoadTest() {
    if (isLoadTesting) return;

    // Серверлердің қосулы екенін тексеру
    try {
        const chk = await fetch("/lb/stats");
        const chkData = await chk.json();
        if (chkData.healthy_backends === 0) {
            alert("⚠️ Барлық серверлер өшірулі! Сынақты бастау үшін алдымен «Барлық серверлерді қалыпты режимге қайтару» батырмасын басыңыз.");
            return;
        }
    } catch (e) {}

    isLoadTesting = true;

    const totalRequests = Math.max(1, Math.min(3000, parseInt(document.getElementById("testReqCount").value) || 200));
    const concurrency = Math.max(1, Math.min(100, parseInt(document.getElementById("testConcurrency").value) || 15));
    const workloadType = document.getElementById("testWorkloadType").value;

    const btn = document.getElementById("btnRunTest");
    btn.disabled = true;
    btn.innerText = "⏳ Сынақ жүруде...";

    const progressBox = document.getElementById("testProgressBox");
    const progressBar = document.getElementById("progressBar");
    const progressText = document.getElementById("progressText");
    const rpsLive = document.getElementById("testRpsLive");
    const summaryBox = document.getElementById("benchmarkSummary");

    progressBox.style.display = "flex";
    summaryBox.style.display = "none";
    progressBar.style.width = "0%";

    let completed = 0;
    let successful = 0;
    let failed = 0;
    let latencies = [];
    const startTime = performance.now();

    // Workload параметрлері
    let delay = 0.01;
    let cpu = 50;
    if (workloadType === "heavy_io") delay = 0.08;
    if (workloadType === "cpu") { delay = 0.005; cpu = 800; }

    let currentIndex = 0;

    async function worker() {
        while (currentIndex < totalRequests) {
            const reqId = ++currentIndex;
            const reqStart = performance.now();
            try {
                const res = await fetch(`/api/work?delay=${delay}&cpu_intensity=${cpu}&request_id=${reqId}`, { signal: AbortSignal.timeout(15000) });
                await res.arrayBuffer();
                if (res.ok) {
                    successful++;
                } else {
                    failed++;
                }
            } catch (err) {
                failed++;
            } finally {
                const reqEnd = performance.now();
                latencies.push(reqEnd - reqStart);
                completed++;

                // Прогресті жаңарту
                const pct = Math.round((completed / totalRequests) * 100);
                progressBar.style.width = `${pct}%`;
                progressText.innerText = `Орындалуда: ${completed}/${totalRequests} (${pct}%)`;

                const elapsedSec = (performance.now() - startTime) / 1000;
                const currentRps = (completed / elapsedSec).toFixed(1);
                rpsLive.innerText = `${currentRps} RPS`;
            }
        }
    }

    // Параллель жұмысшыларды жіберу
    const workers = [];
    for (let i = 0; i < concurrency; i++) {
        workers.push(worker());
    }

    await Promise.all(workers);

    const totalElapsedSec = (performance.now() - startTime) / 1000;
    const finalRps = (successful / totalElapsedSec).toFixed(1);
    const avgLatency = (latencies.reduce((a, b) => a + b, 0) / latencies.length).toFixed(1);
    const successRate = ((successful / completed) * 100).toFixed(1);

    // Қорытынды көрсеткіштер
    document.getElementById("bmRps").innerText = finalRps;
    document.getElementById("bmAvgLatency").innerText = `${avgLatency} ms`;
    document.getElementById("bmSuccessRate").innerText = `${successRate}%`;

    summaryBox.style.display = "grid";
    btn.disabled = false;
    btn.innerText = "Сынақты қайталау";
    isLoadTesting = false;

    // Соңғы статистиканы тарту
    fetchStats();
    showToast(`✅ Тест аяқталды: ${finalRps} RPS, сәттілігі ${successRate}%`, true);
}

// Метрикаларды нөлдеу
async function resetMetrics() {
    try {
        const res = await fetch("/lb/metrics/reset", { method: "POST" });
        if (res.ok) {
            showToast("🔄 Барлық есептегіштер мен графиктер нөлден тазартылды!", true);
            await fetchStats();
        }
    } catch (e) {
        showToast("Метрикаларды тазарту қатесі: " + e, false);
    }
}

// Redis кэшін тазарту
async function flushCache() {
    try {
        const res = await fetch("/lb/cache/flush", { method: "POST" });
        if (res.ok) {
            showToast("🗑️ Redis кэші толығымен тазартылды!", true);
            await fetchStats();
        } else {
            showToast("Кэшті тазарту сәтсіз", false);
        }
    } catch (e) {
        showToast("Қате: " + e, false);
    }
}

// Redis кэшін қыздыру (Warmup)
async function warmupCache() {
    try {
        showToast("🔥 Кэшті қыздыру орындалуда...", true);
        const res = await fetch("/lb/cache/warmup", { method: "POST" });
        if (res.ok) {
            showToast("✅ Барлық тауарлар санаты Redis кэшіне сақталды (HIT)!", true);
            await fetchStats();
        } else {
            showToast("Қыздыру сәтсіз", false);
        }
    } catch (e) {
        showToast("Қате: " + e, false);
    }
}

// Хабарлама көрсету (Toast)
function showToast(msg, isSuccess = true) {
    const existing = document.getElementById("adminToast");
    if (existing) existing.remove();

    const toast = document.createElement("div");
    toast.id = "adminToast";
    toast.style.position = "fixed";
    toast.style.bottom = "24px";
    toast.style.right = "24px";
    toast.style.background = isSuccess ? "#10b981" : "#ef4444";
    toast.style.color = "white";
    toast.style.padding = "12px 20px";
    toast.style.borderRadius = "8px";
    toast.style.fontWeight = "600";
    toast.style.fontSize = "13px";
    toast.style.boxShadow = "0 8px 24px rgba(0,0,0,0.35)";
    toast.style.zIndex = "9999";
    toast.innerText = msg;
    document.body.appendChild(toast);
    setTimeout(() => toast.remove(), 2500);
}
