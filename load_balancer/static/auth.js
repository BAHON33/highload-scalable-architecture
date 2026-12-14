// Keep the optional control token in this tab only. It is never embedded in HTML.
function setAdminToken() {
    const value = prompt("Admin token (бос мән — токенді өшіру):", "");
    if (value === null) return;
    if (value) sessionStorage.setItem("cloudscale_admin_token", value);
    else sessionStorage.removeItem("cloudscale_admin_token");
}
const originalFetch = window.fetch.bind(window);
window.fetch = async function(input, options = {}) {
    const url = new URL(input instanceof Request ? input.url : input, location.href);
    const token = sessionStorage.getItem("cloudscale_admin_token");
    if (url.origin === location.origin && token) {
        const headers = new Headers(options.headers || (input instanceof Request ? input.headers : {}));
        headers.set("X-Admin-Token", token);
        options = { ...options, headers };
    }
    return originalFetch(input, options);
};
