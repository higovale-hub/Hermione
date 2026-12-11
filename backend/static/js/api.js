/**
 * Hermione API Client - HTTP wrapper with JWT management
 */
window.API = (() => {
    const BASE_URL = '/api/v1';

    function getToken() {
        return localStorage.getItem('hermione_token');
    }

    function setToken(token) {
        localStorage.setItem('hermione_token', token);
    }

    function clearToken() {
        localStorage.removeItem('hermione_token');
    }

    function isAuthenticated() {
        return !!getToken();
    }

    async function request(method, path, body = null, options = {}) {
        const headers = { 'Content-Type': 'application/json' };
        const token = getToken();
        if (token) {
            headers['Authorization'] = `Bearer ${token}`;
        }

        const config = { method, headers };
        if (body) {
            config.body = JSON.stringify(body);
        }

        // For file uploads
        if (options.isFormData) {
            delete headers['Content-Type'];
            config.body = body;
            config.headers = { 'Authorization': `Bearer ${token}` };
        }

        const response = await fetch(`${BASE_URL}${path}`, config);

        // Only intercept 401 for non-auth endpoints
        // (login/register legitimately return 401 for bad credentials)
        if (response.status === 401 && !path.startsWith('/auth/')) {
            clearToken();
            window.Auth.showLogin();
            throw new Error('Unauthorized');
        }

        return response;
    }

    async function get(path) {
        const resp = await request('GET', path);
        return resp.json();
    }

    async function post(path, body) {
        const resp = await request('POST', path, body);
        return resp;
    }

    async function postJson(path, body) {
        const resp = await request('POST', path, body);
        return resp.json();
    }

    async function uploadFile(path, formData) {
        const resp = await request('POST', path, formData, { isFormData: true });
        return resp;
    }

    return { getToken, setToken, clearToken, isAuthenticated, get, post, postJson, uploadFile, BASE_URL };
})();
