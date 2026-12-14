// CloudTech E-Commerce Store Frontend Logic
let allProducts = [];
let catalogueController = null;
let currentCategory = "all";
let currentSort = "default";
let cart = [];
let pendingOrder = null;
try { pendingOrder = JSON.parse(sessionStorage.getItem("cloudscale_pending_order") || "null"); } catch { sessionStorage.removeItem("cloudscale_pending_order"); }

document.addEventListener("DOMContentLoaded", () => {
    loadCartFromStorage();
    loadCustomerInfo();
    loadProducts();
});

// Себетті жергілікті жадтан оқу (LocalStorage)
function loadCartFromStorage() {
    try {
        const saved = localStorage.getItem("cloudtech_cart");
        if (saved) {
            cart = JSON.parse(saved);
            updateCartBadge();
        }
    } catch (e) {
        cart = [];
    }
}

function saveCartToStorage() {
    try {
        localStorage.setItem("cloudtech_cart", JSON.stringify(cart));
    } catch (e) {}
}

// Тұтынушы деректерін сақтау/оқу
function loadCustomerInfo() {
    try {
        const name = localStorage.getItem("cloudtech_cust_name") || "Емтихан демо";
        const phone = localStorage.getItem("cloudtech_cust_phone") || "+7 000 000 00 00";
        const addr = localStorage.getItem("cloudtech_cust_addr") || "Демо мекенжай";

        const nameInput = document.getElementById("custName");
        const phoneInput = document.getElementById("custPhone");
        const addrInput = document.getElementById("custAddr");

        if (nameInput) nameInput.value = name;
        if (phoneInput) phoneInput.value = phone;
        if (addrInput) addrInput.value = addr;
    } catch (e) {}
}

function saveCustomerInfo() {
    try {
        const nameInput = document.getElementById("custName");
        const phoneInput = document.getElementById("custPhone");
        const addrInput = document.getElementById("custAddr");

        if (nameInput) localStorage.setItem("cloudtech_cust_name", nameInput.value);
        if (phoneInput) localStorage.setItem("cloudtech_cust_phone", phoneInput.value);
        if (addrInput) localStorage.setItem("cloudtech_cust_addr", addrInput.value);
    } catch (e) {}
}

// Тауарларды жүктеу
async function loadProducts(category = "all", search = "") {
    const grid = document.getElementById("productsGrid");
    const startTs = performance.now();

    try {
        let url = `/api/products?category=${category}`;
        if (search) url += `&search=${encodeURIComponent(search)}`;

        if (catalogueController) catalogueController.abort();
        catalogueController = new AbortController();
        const res = await fetch(url, { signal: catalogueController.signal });
        const data = await res.json();
        const latency = Math.round(performance.now() - startTs);

        if (!res.ok || !data.products) {
            grid.innerHTML = `
                <div style="grid-column: 1/-1; text-align: center; padding: 40px; background: #1e293b; border-radius: 12px; border: 1px solid #334155;">
                    <div style="font-size: 40px; margin-bottom: 12px;">⚠️</div>
                    <h3 style="color: #ef4444; margin-bottom: 8px;">Бұлттық серверлер жауап бермеді</h3>
                    <p style="color: #94a3b8; margin-bottom: 16px;">Серверлерді қалыпты режимге қайтару үшін мына батырманы басыңыз:</p>
                    <button onclick="restoreAndReload()" style="background: #10b981; color: white; border: none; padding: 12px 24px; border-radius: 8px; font-weight: 700; cursor: pointer;">
                        ✅ Серверлерді қалпына келтіру және дүкенді жүктеу
                    </button>
                </div>
            `;
            document.getElementById("handledByTag").innerText = "Барлық серверлер OFFLINE";
            return;
        }

        // Бұлттық мониторинг индикаторы
        const handledByNode = res.headers.get("x-handled-by-node") || data.handled_by || "Cloud-Node";
        document.getElementById("handledByTag").innerText = handledByNode;
        document.getElementById("latencyTag").innerText = `${latency} ms`;

        // Redis кэш / Дерекқор қайнаркөзін көрсету
        const cacheTag = document.getElementById("cacheSourceTag");
        if (cacheTag) {
            const isHit = (data.source === "REDIS_CACHE" || data.cache_hit === true);
            const queryTime = data.query_time_ms !== undefined ? `${data.query_time_ms} ms` : "";
            if (isHit) {
                cacheTag.innerText = `⚡ REDIS CACHE (HIT ${queryTime})`;
                cacheTag.style.background = "rgba(16, 185, 129, 0.2)";
                cacheTag.style.color = "#34d399";
                cacheTag.style.border = "1px solid rgba(16, 185, 129, 0.4)";
            } else {
                cacheTag.innerText = `🗄️ ${data.source === "POSTGRESQL_DB" ? "POSTGRESQL" : "SQLITE"} (MISS ${queryTime})`;
                cacheTag.style.background = "rgba(59, 130, 246, 0.2)";
                cacheTag.style.color = "#60a5fa";
                cacheTag.style.border = "1px solid rgba(59, 130, 246, 0.4)";
            }
        }

        allProducts = data.products || [];
        applySortAndRender();

    } catch (err) {
        if (err.name === "AbortError") return;
        console.error("Тауарларды алу қатесі:", err);
        grid.innerHTML = `
            <div style="grid-column: 1/-1; text-align: center; padding: 40px; background: #1e293b; border-radius: 12px; border: 1px solid #334155;">
                <div style="font-size: 40px; margin-bottom: 12px;">⚠️</div>
                <h3 style="color: #ef4444; margin-bottom: 8px;">Сервермен байланыс жоқ</h3>
                <p style="color: #94a3b8; margin-bottom: 16px;">Load Balancer немесе серверлер басталуда...</p>
                <button onclick="restoreAndReload()" style="background: #10b981; color: white; border: none; padding: 12px 24px; border-radius: 8px; font-weight: 700; cursor: pointer;">
                    🔄 Қайта жүктеу
                </button>
            </div>
        `;
    }
}

async function restoreAndReload() {
    try {
        await fetch("/lb/chaos/reset_all", { method: "POST" });
        await new Promise(r => setTimeout(r, 600));
        await loadProducts();
    } catch (e) {
        await loadProducts();
    }
}

// Сұрыптауды басқару
function handleSortChange() {
    currentSort = document.getElementById("sortSelect").value;
    applySortAndRender();
}

function applySortAndRender() {
    let sorted = [...allProducts];

    if (currentSort === "price_asc") {
        sorted.sort((a, b) => a.price - b.price);
    } else if (currentSort === "price_desc") {
        sorted.sort((a, b) => b.price - a.price);
    } else if (currentSort === "rating") {
        sorted.sort((a, b) => b.rating - a.rating);
    }

    renderProducts(sorted);
}

// Тауарларды карта түрінде салу
function renderProducts(products) {
    const grid = document.getElementById("productsGrid");
    grid.innerHTML = "";

    if (products.length === 0) {
        grid.innerHTML = `<div class="empty-state" style="grid-column: 1/-1; text-align: center; padding: 50px; color: var(--text-secondary);">Тауарлар табылмады.</div>`;
        return;
    }

    products.forEach(p => {
        const card = document.createElement("div");
        card.className = "product-card";
        const isLowStock = p.stock <= 5;
        const stockBadgeClass = isLowStock ? "style='background: rgba(239, 68, 68, 0.2); color: #f87171; border: 1px solid rgba(239, 68, 68, 0.4);'" : "";

        card.innerHTML = `
            <div class="product-img-wrapper">
                <img src="${escapeHtml(p.image)}" alt="${escapeHtml(p.title)}" loading="lazy" onerror="this.onerror=null;this.src='/static/product-placeholder.svg'">
                <span class="product-stock-badge" ${stockBadgeClass}>${p.stock} дана қалды</span>
            </div>
            <div class="product-info">
                <div class="product-meta">
                    <span class="product-rating">★ ${p.rating} (${p.reviews})</span>
                    <span>${getCategoryName(p.category)}</span>
                </div>
                <h3 class="product-title">${escapeHtml(p.title)}</h3>
                <p class="product-desc">${escapeHtml(p.description)}</p>
                <div class="product-bottom">
                    <span class="product-price">${formatKZT(p.price)}</span>
                    <button class="btn-add-cart" onclick="addToCart(${p.id})">🛒 Себетке</button>
                </div>
            </div>
        `;
        grid.appendChild(card);
    });
}

function getCategoryName(cat) {
    switch (cat) {
        case "laptops": return "Ноутбуктер";
        case "smartphones": return "Смартфондар";
        case "accessories": return "Құлаққаптар";
        case "watches": return "Сағаттар";
        default: return "Электроника";
    }
}

function formatKZT(amount) {
    return new Intl.NumberFormat("kk-KZ").format(amount) + " ₸";
}

// Категория сүзгісі
function filterCategory(cat) {
    currentCategory = cat;
    document.querySelectorAll(".cat-btn").forEach(b => {
        b.classList.toggle("active", b.getAttribute("data-cat") === cat);
    });
    const searchVal = document.getElementById("searchInput").value;
    loadProducts(cat, searchVal);
}

// Іздеу
let searchTimeout = null;
function handleSearch() {
    clearTimeout(searchTimeout);
    searchTimeout = setTimeout(() => {
        const q = document.getElementById("searchInput").value;
        loadProducts(currentCategory, q);
    }, 250);
}

// Себет логикасы
function addToCart(productId) {
    const prod = allProducts.find(p => p.id === productId);
    if (!prod) return;

    const existing = cart.find(c => c.id === productId);
    if ((existing?.qty || 0) >= prod.stock) { showToast("Қоймада жеткілікті тауар жоқ"); return; }
    if (existing) {
        existing.qty += 1;
    } else {
        cart.push({ ...prod, qty: 1 });
    }

    saveCartToStorage();
    updateCartBadge();
    showToast(`✅ «${prod.title}» себетке қосылды!`);
}

function updateCartBadge() {
    const totalCount = cart.reduce((sum, item) => sum + item.qty, 0);
    const badge = document.getElementById("cartCountBadge");
    if (badge) badge.innerText = totalCount;
}

function toggleCartModal() {
    const modal = document.getElementById("cartModal");
    if (modal.style.display === "none" || !modal.style.display) {
        renderCartItems();
        modal.style.display = "flex";
    } else {
        modal.style.display = "none";
    }
}

function renderCartItems() {
    const container = document.getElementById("cartItemsContainer");
    const summaryBlock = document.getElementById("cartSummaryBlock");
    container.innerHTML = "";

    if (cart.length === 0) {
        container.innerHTML = `
            <div style="text-align: center; padding: 40px 20px;">
                <div style="font-size: 40px; margin-bottom: 10px;">🛒</div>
                <p style="color: var(--text-secondary); font-size: 15px;">Себетіңіз әзірге бос.</p>
                <button onclick="toggleCartModal()" style="margin-top: 15px; background: var(--accent); color: white; border: none; padding: 8px 16px; border-radius: 8px; cursor: pointer;">
                    Тауарларды таңдау
                </button>
            </div>
        `;
        if (summaryBlock) summaryBlock.style.display = "none";
        return;
    }

    if (summaryBlock) summaryBlock.style.display = "block";
    let total = 0;

    cart.forEach(item => {
        const itemTotal = item.price * item.qty;
        total += itemTotal;

        const row = document.createElement("div");
        row.className = "cart-item";
        row.innerHTML = `
            <div style="flex: 1;">
                <div class="ci-title" style="font-weight: 700; font-size: 14px;">${escapeHtml(item.title)}</div>
                <div class="ci-price" style="color: var(--text-secondary); font-size: 12px; margin-top: 4px;">
                    ${formatKZT(item.price)} × ${item.qty} = <strong style="color: white;">${formatKZT(itemTotal)}</strong>
                </div>
            </div>
            <div class="ci-qty-controls" style="display: flex; align-items: center; gap: 8px;">
                <button class="ci-btn-qty" onclick="changeQty(${item.id}, -1)">-</button>
                <span style="font-weight: 700; min-width: 20px; text-align: center;">${item.qty}</span>
                <button class="ci-btn-qty" onclick="changeQty(${item.id}, 1)">+</button>
                <button onclick="removeItemFromCart(${item.id})" style="background: none; border: none; color: #ef4444; cursor: pointer; margin-left: 6px; font-size: 14px;" title="Өшіру">🗑️</button>
            </div>
        `;
        container.appendChild(row);
    });

    document.getElementById("cartTotalPrice").innerText = formatKZT(total);
}

function changeQty(productId, delta) {
    const item = cart.find(c => c.id === productId);
    if (!item) return;

    if (delta > 0 && item.qty >= item.stock) return;
    item.qty += delta;
    if (item.qty <= 0) {
        cart = cart.filter(c => c.id !== productId);
    }
    saveCartToStorage();
    updateCartBadge();
    renderCartItems();
}

function removeItemFromCart(productId) {
    cart = cart.filter(c => c.id !== productId);
    saveCartToStorage();
    updateCartBadge();
    renderCartItems();
    showToast("🗑️ Тауар себеттен өшірілді");
}

// Тапсырыс беру (POST /api/orders)
async function submitOrder() {
    if (cart.length === 0) {
        alert("Себет бос! Алдымен тауар таңдаңыз.");
        return;
    }

    const name = document.getElementById("custName").value.trim();
    const phone = document.getElementById("custPhone").value.trim();
    const addr = document.getElementById("custAddr").value.trim();

    if (!name || !phone || !addr) {
        alert("Өтінеміз, аты-жөніңіз бен телефон нөміріңізді толтырыңыз!");
        return;
    }

    saveCustomerInfo();

    const btn = document.getElementById("btnCheckout");
    btn.disabled = true;
    btn.innerText = "⏳ Бұлтқа жіберілуде (ACID Transaction)...";

    try {
        const payload = {
            customer_name: name,
            phone: phone,
            address: addr,
            items: cart.map(i => ({
                product_id: i.id,
                quantity: i.qty
            }))
        };

        const serialized = JSON.stringify(payload);
        if (pendingOrder && pendingOrder.payload !== serialized) {
            alert("Алдыңғы тапсырыстың жауабы белгісіз. Алдымен сол тапсырысты қайта жіберіңіз немесе тарихын тексеріңіз.");
            return;
        }
        if (!pendingOrder) {
            pendingOrder = { key: crypto.randomUUID(), payload: serialized };
            sessionStorage.setItem("cloudscale_pending_order", JSON.stringify(pendingOrder));
        }
        const res = await fetch("/api/orders", {
            method: "POST",
            headers: { "Content-Type": "application/json", "Idempotency-Key": pendingOrder.key },
            body: serialized
        });

        const data = await res.json();

        if (!res.ok) {
            if (res.status >= 400 && res.status < 500 && res.status !== 409) {
                pendingOrder = null;
                sessionStorage.removeItem("cloudscale_pending_order");
            }
            alert("Тапсырыс қабылданбады: " + (data.detail || "Қате орын алды"));
            return;
        }

        const handledBy = res.headers.get("x-handled-by-node") || data.processed_by || "Cloud-Node";

        // Табысты модальді толтыру
        document.getElementById("confirmedOrderId").innerText = `Тапсырыс #${data.order_id}`;
        document.getElementById("confirmedNode").innerText = `${handledBy} (Порт: ${data.server_port || 8000})`;
        document.getElementById("confirmedTotal").innerText = formatKZT(data.total_amount_kzt);

        pendingOrder = null;
        sessionStorage.removeItem("cloudscale_pending_order");
        // Себетті тазарту
        toggleCartModal();
        cart = [];
        saveCartToStorage();
        updateCartBadge();

        document.getElementById("orderSuccessModal").style.display = "flex";

        // Тауарлар қалдығын қайта жүктеу
        loadProducts(currentCategory);

    } catch (err) {
        alert("Тапсырыс беру кезінде желілік қате: " + err);
    } finally {
        btn.disabled = false;
        btn.innerText = "✅ Тапсырысты Рәсімдеу (Бұлтқа жіберу)";
    }
}

function closeSuccessModal() {
    document.getElementById("orderSuccessModal").style.display = "none";
}

// Тапсырыстар тарихын көрсету модалі
async function toggleOrdersModal() {
    const modal = document.getElementById("ordersModal");
    if (modal.style.display === "none" || !modal.style.display) {
        modal.style.display = "flex";
        await loadOrdersHistory();
    } else {
        modal.style.display = "none";
    }
}

async function loadOrdersHistory() {
    const container = document.getElementById("ordersHistoryContainer");
    container.innerHTML = `<div style="text-align: center; padding: 20px; color: var(--text-secondary);">Дерекқордан жүктелуде...</div>`;

    try {
        const res = await fetch("/api/orders");
        if (!res.ok) {
            container.innerHTML = `<div style="text-align: center; color: #ef4444; padding: 20px;">Тапсырыстарды оқу сәтсіз болды.</div>`;
            return;
        }

        const data = await res.json();
        const orders = data.orders || [];

        if (orders.length === 0) {
            container.innerHTML = `
                <div style="text-align: center; padding: 30px 20px; color: var(--text-secondary);">
                    Әзірге жасалған тапсырыстар жоқ. Себеттен алғашқы тапсырысыңызды рәсімдеңіз!
                </div>
            `;
            return;
        }

        container.innerHTML = "";
        orders.forEach(ord => {
            const dateStr = ord.created_at ? new Date(ord.created_at * 1000).toLocaleString("kk-KZ") : "Жаңа";
            const card = document.createElement("div");
            card.className = "order-history-card";
            card.innerHTML = `
                <div class="oh-header">
                    <div>
                        <span class="oh-id">#${ord.id}</span>
                        <span style="font-size: 13px; color: white; margin-left: 8px;">${escapeHtml(ord.customer_name)}</span>
                    </div>
                    <span class="oh-date">${dateStr}</span>
                </div>
                <div style="font-size: 12px; color: var(--text-secondary);">
                    📍 Мекенжай: ${escapeHtml(ord.address || "Көрсетілмеген")} | 📞 ${escapeHtml(ord.phone || "")}
                </div>
                <div class="oh-body">
                    <div>
                        <span class="oh-node-badge">Өңдеді: ${ord.processed_by || "Node"}</span>
                        <span style="color: var(--text-muted); font-size: 12px; margin-left: 8px;">${ord.items_count} тауар</span>
                    </div>
                    <span class="oh-total">${formatKZT(ord.total_amount_kzt)}</span>
                </div>
            `;
            container.appendChild(card);
        });

    } catch (e) {
        container.innerHTML = `<div style="text-align: center; color: #ef4444; padding: 20px;">Дерекқор қатесі: ${e}</div>`;
    }
}

// Хабарлама көрсету (Toast)
function showToast(msg) {
    const existing = document.getElementById("shopToast");
    if (existing) existing.remove();

    const toast = document.createElement("div");
    toast.id = "shopToast";
    toast.style.position = "fixed";
    toast.style.bottom = "24px";
    toast.style.right = "24px";
    toast.style.background = "#10b981";
    toast.style.color = "white";
    toast.style.padding = "12px 20px";
    toast.style.borderRadius = "8px";
    toast.style.fontWeight = "600";
    toast.style.fontSize = "13px";
    toast.style.boxShadow = "0 8px 24px rgba(0,0,0,0.35)";
    toast.style.zIndex = "99999";
    toast.innerText = msg;
    document.body.appendChild(toast);
    setTimeout(() => toast.remove(), 2500);
}

function escapeHtml(value) {
    const element = document.createElement("span");
    element.textContent = String(value);
    return element.innerHTML.replaceAll('"', "&quot;").replaceAll("'", "&#39;");
}
