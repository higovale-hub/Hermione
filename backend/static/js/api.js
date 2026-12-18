/**
 * Hermione API Client - HTTP wrapper with JWT, Remember Me & silent refresh
 */
window.API = (() => {
    const BASE_URL = '/api/v1';
    const TOKEN_KEY = 'hermione_token';
    const REFRESH_KEY = 'hermione_refresh_token';
    const REMEMBER_KEY = 'hermione_remember_me';

    function getRememberMe() {
        return localStorage.getItem(REMEMBER_KEY) !== 'false';
    }

    function getToken() {
        return localStorage.getItem(TOKEN_KEY) || sessionStorage.getItem(TOKEN_KEY);
    }

    function getRefreshToken() {
        return localStorage.getItem(REFRESH_KEY) || sessionStorage.getItem(REFRESH_KEY);
    }

    function setTokens(accessToken, refreshToken = null, rememberMe = true) {
        try {
            localStorage.setItem(REMEMBER_KEY, rememberMe ? 'true' : 'false');
            const target = rememberMe ? localStorage : sessionStorage;
            const other = rememberMe ? sessionStorage : localStorage;

            other.removeItem(TOKEN_KEY);
            other.removeItem(REFRESH_KEY);

            if (accessToken) target.setItem(TOKEN_KEY, accessToken);
            if (refreshToken) target.setItem(REFRESH_KEY, refreshToken);
        } catch (_) {
            // Non-fatal in restricted storage modes
        }
    }

    function setToken(token) {
        setTokens(token, getRefreshToken(), getRememberMe());
    }

    function clearToken() {
        localStorage.removeItem(TOKEN_KEY);
        localStorage.removeItem(REFRESH_KEY);
        sessionStorage.removeItem(TOKEN_KEY);
        sessionStorage.removeItem(REFRESH_KEY);
    }

    function isTokenExpired(token) {
        if (!token) return true;
        try {
            const parts = token.split('.');
            if (parts.length !== 3) return true;
            const payload = JSON.parse(atob(parts[1].replace(/-/g, '+').replace(/_/g, '/')));
            if (!payload.exp) return true;
            return payload.exp * 1000 <= Date.now() + 5000;
        } catch (_) {
            return true;
        }
    }

    function isAuthenticated() {
        const token = getToken();
        return !!token && !isTokenExpired(token);
    }

    async function refreshAccessToken() {
        const refreshToken = getRefreshToken();
        if (!refreshToken) return null;

        try {
            const resp = await fetch(`${BASE_URL}/auth/refresh`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ refresh_token: refreshToken }),
            });
            if (!resp.ok) {
                clearToken();
                return null;
            }
            const data = await resp.json();
            if (!data.access_token) {
                clearToken();
                return null;
            }
            const remember = localStorage.getItem(REFRESH_KEY) !== null || getRememberMe();
            setTokens(data.access_token, data.refresh_token || refreshToken, remember);
            return data.access_token;
        } catch (_) {
            return null;
        }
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
            config.headers = token ? { 'Authorization': `Bearer ${token}` } : {};
        }

        let response = await fetch(`${BASE_URL}${path}`, config);

        // Try silent token refresh once on 401 for non-auth endpoints
        if (response.status === 401 && !path.startsWith('/auth/') && !options._retried) {
            const newToken = await refreshAccessToken();
            if (newToken) {
                return request(method, path, body, { ...options, _retried: true });
            }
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

    async function del(path) {
        const resp = await request('DELETE', path);
        return resp.json().catch(() => ({}));
    }

    async function uploadFile(path, formData) {
        const resp = await request('POST', path, formData, { isFormData: true });
        return resp;
    }

    return {
        getToken,
        getRefreshToken,
        getRememberMe,
        setToken,
        setTokens,
        clearToken,
        isTokenExpired,
        isAuthenticated,
        refreshAccessToken,
        get,
        post,
        postJson,
        delete: del,
        uploadFile,
        BASE_URL,
    };
})();
